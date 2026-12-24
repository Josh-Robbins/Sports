package scheduler

import (
	"context"
	"log/slog"
	"time"

	"github.com/covalentdesigns/ncaa-live/internal/ent"
	"github.com/covalentdesigns/ncaa-live/internal/ent/game"
	"github.com/covalentdesigns/ncaa-live/internal/ent/sourcestate"
	"github.com/covalentdesigns/ncaa-live/internal/jobs"
	"github.com/covalentdesigns/ncaa-live/internal/store"
)

// Scheduler decides when a source is worth asking again. It sleeps until the
// next due time instead of looping on a fixed interval.
type Scheduler struct {
	Store    *store.Store
	Enqueuer *jobs.Enqueuer
	Log      *slog.Logger
	Kick     chan struct{}
}

// New builds a scheduler.
func New(st *store.Store, enq *jobs.Enqueuer, log *slog.Logger) *Scheduler {
	return &Scheduler{Store: st, Enqueuer: enq, Log: log, Kick: make(chan struct{}, 1)}
}

var sources = []string{"ncaa-bracket", "ncaa-stats", "espn-news"}

// Run sleeps until the next source is due, then enqueues one ingest job.
func (s *Scheduler) Run(ctx context.Context) {
	for {
		wait := s.tick(ctx)
		timer := time.NewTimer(wait)
		select {
		case <-ctx.Done():
			timer.Stop()
			return
		case <-timer.C:
		case <-s.Kick:
			timer.Stop()
		}
	}
}

// Wake asks the scheduler to recompute without waiting for the timer.
func (s *Scheduler) Wake() {
	select {
	case s.Kick <- struct{}{}:
	default:
	}
}

func (s *Scheduler) tick(ctx context.Context) time.Duration {
	now := time.Now().UTC()

	for _, source := range sources {
		interval, reason := s.intervalFor(ctx, source)
		row, err := s.Store.Client.SourceState.Query().
			Where(sourcestate.SourceEQ(source)).
			Only(ctx)
		if ent.IsNotFound(err) {
			row, err = s.Store.Client.SourceState.Create().
				SetSource(source).
				SetNextCheckAt(now.Add(2 * time.Second)).
				SetIntervalSeconds(int(interval.Seconds())).
				SetReason(reason).
				Save(ctx)
		}
		if err != nil {
			s.Log.Error("source state", "source", source, "error", err)
			continue
		}

		next := row.NextCheckAt
		if row.Reason != reason || row.IntervalSeconds != int(interval.Seconds()) {
			// Do not postpone an overdue fetch, including the first startup ingest.
			if candidate := now.Add(interval); next.After(candidate) {
				next = candidate
			}
			if _, err := s.Store.Client.SourceState.UpdateOneID(row.ID).
				SetNextCheckAt(next).
				SetIntervalSeconds(int(interval.Seconds())).
				SetReason(reason).
				Save(ctx); err != nil {
				s.Log.Error("update source state", "source", source, "error", err)
			}
		}

		if next.After(now) {
			continue
		}

		open, err := s.Enqueuer.HasOpenSource(ctx, "ingest", source)
		if err != nil || open {
			continue
		}

		if _, err := s.Enqueuer.Enqueue(ctx, "ingest", map[string]any{"source": source}); err != nil {
			s.Log.Error("enqueue ingest", "source", source, "error", err)
			continue
		}

		if _, err := s.Store.Client.SourceState.UpdateOneID(row.ID).
			SetLastCheckedAt(now.Format(time.RFC3339)).
			SetNextCheckAt(now.Add(interval)).
			Save(ctx); err != nil {
			s.Log.Error("mark source checked", "source", source, "error", err)
		}
	}

	return s.untilNext(ctx, now)
}

func (s *Scheduler) intervalFor(ctx context.Context, source string) (time.Duration, string) {
	if source == "espn-news" {
		return s.newsInterval(ctx)
	}
	return s.interval(ctx)
}

// newsInterval keeps the headline feed fresh without polling like a score feed.
func (s *Scheduler) newsInterval(ctx context.Context) (time.Duration, string) {
	now := time.Now().UTC()

	live, err := s.Store.Client.Game.Query().Where(game.StatusEQ("live")).Exist(ctx)
	if err == nil && live {
		return 15 * time.Minute, "live game news"
	}

	games, err := s.Store.Client.Game.Query().
		Where(game.StatusEQ("scheduled"), game.StartsAtNEQ("")).
		Order(ent.Asc(game.FieldStartsAt)).
		Limit(1).
		All(ctx)
	if err == nil && len(games) > 0 && games[0].StartsAt != "" {
		if starts, err := time.Parse(time.RFC3339, games[0].StartsAt); err == nil {
			if starts.Sub(now) <= 2*time.Hour && starts.After(now.Add(-3*time.Hour)) {
				return 15 * time.Minute, "tip-off news"
			}
		}
	}

	scheduled, err := s.Store.Client.Game.Query().
		Where(game.StatusEQ("scheduled")).
		Exist(ctx)
	if err == nil && scheduled {
		return time.Hour, "tournament news"
	}
	return 6 * time.Hour, "off-season news"
}

// interval picks the adaptive delay from the bracket state.
func (s *Scheduler) interval(ctx context.Context) (time.Duration, string) {
	now := time.Now().UTC()

	live, err := s.Store.Client.Game.Query().Where(game.StatusEQ("live")).Exist(ctx)
	if err == nil && live {
		return 20 * time.Second, "live game"
	}

	games, err := s.Store.Client.Game.Query().
		Where(game.StatusEQ("scheduled")).
		Order(ent.Asc(game.FieldStartsAt)).
		Limit(1).
		All(ctx)
	if err == nil && len(games) > 0 && games[0].StartsAt != "" {
		if starts, err := time.Parse(time.RFC3339, games[0].StartsAt); err == nil {
			if starts.Sub(now) <= 2*time.Hour && starts.After(now.Add(-3*time.Hour)) {
				return 2 * time.Minute, "tip-off within 2h"
			}
			if starts.After(now) {
				return 10 * time.Minute, "tournament active"
			}
		}
	}

	any, err := s.Store.Client.Game.Query().Exist(ctx)
	if err == nil && any {
		return 6 * time.Hour, "tournament idle"
	}

	return 24 * time.Hour, "off-season"
}

func (s *Scheduler) untilNext(ctx context.Context, now time.Time) time.Duration {
	rows, err := s.Store.Client.SourceState.Query().All(ctx)
	if err != nil || len(rows) == 0 {
		return time.Minute
	}
	next := rows[0].NextCheckAt
	for _, row := range rows[1:] {
		if row.NextCheckAt.Before(next) {
			next = row.NextCheckAt
		}
	}
	wait := time.Until(next)
	if wait < time.Second {
		return time.Second
	}
	return wait
}
