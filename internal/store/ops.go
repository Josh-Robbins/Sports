package store

import (
	"context"
	"sort"
	"time"

	"github.com/covalentdesigns/ncaa-live/internal/ent"
	"github.com/covalentdesigns/ncaa-live/internal/ent/ingestrun"
	"github.com/covalentdesigns/ncaa-live/internal/ent/job"
	"github.com/covalentdesigns/ncaa-live/internal/ent/modelrun"
	"github.com/covalentdesigns/ncaa-live/internal/ent/sourcesnapshot"
	"github.com/covalentdesigns/ncaa-live/internal/ent/sourcestate"

	livev1 "github.com/covalentdesigns/ncaa-live/gen/go/live/v1"
)

// Ops returns the operator view: jobs, runs, snapshots and schedules.
func (s *Store) Ops(ctx context.Context, operator bool) (*livev1.OpsState, error) {
	season, err := s.resolveSeason(ctx, 0)
	if err != nil {
		return nil, err
	}

	state := &livev1.OpsState{
		Season:     int32(season),
		Operator:   operator,
		ServerTime: time.Now().UTC().Format(time.RFC3339),
	}

	jobs, err := s.Client.Job.Query().
		Order(ent.Desc(job.FieldID)).
		Limit(20).
		All(ctx)
	if err != nil {
		return nil, err
	}
	for _, row := range jobs {
		state.Jobs = append(state.Jobs, &livev1.JobView{
			Id:         int64(row.ID),
			Kind:       row.Kind,
			Status:     row.Status,
			Attempts:   int32(row.Attempts),
			RunAfter:   row.RunAfter.UTC().Format(time.RFC3339),
			StartedAt:  formatNillable(row.StartedAt),
			FinishedAt: formatNillable(row.FinishedAt),
			Error:      row.Error,
			CreatedAt:  row.CreatedAt.UTC().Format(time.RFC3339),
		})
	}

	ingestRuns, err := s.Client.IngestRun.Query().
		Order(ent.Desc(ingestrun.FieldID)).
		Limit(20).
		All(ctx)
	if err != nil {
		return nil, err
	}
	for _, row := range ingestRuns {
		state.Runs = append(state.Runs, &livev1.RunView{
			Id:         int64(row.ID),
			Kind:       "ingest",
			Source:     row.Source,
			Outcome:    row.Outcome,
			StartedAt:  row.StartedAt,
			FinishedAt: row.FinishedAt,
			Detail:     row.Detail,
		})
	}

	modelRuns, err := s.Client.ModelRun.Query().
		Order(ent.Desc(modelrun.FieldID)).
		Limit(20).
		All(ctx)
	if err != nil {
		return nil, err
	}
	for _, row := range modelRuns {
		state.Runs = append(state.Runs, &livev1.RunView{
			Id:         int64(row.ID),
			Kind:       "model",
			Source:     "model",
			Outcome:    row.Outcome,
			StartedAt:  row.StartedAt,
			FinishedAt: row.FinishedAt,
			Detail:     row.ModelVersion,
		})
	}
	sort.SliceStable(state.Runs, func(i, j int) bool {
		return state.Runs[i].StartedAt > state.Runs[j].StartedAt
	})
	if len(state.Runs) > 20 {
		state.Runs = state.Runs[:20]
	}

	snapshots, err := s.Client.SourceSnapshot.Query().
		Order(ent.Desc(sourcesnapshot.FieldID)).
		Limit(20).
		All(ctx)
	if err != nil {
		return nil, err
	}
	for _, row := range snapshots {
		state.Snapshots = append(state.Snapshots, &livev1.SnapshotView{
			Id:        int64(row.ID),
			Source:    row.Source,
			Url:       row.URL,
			Checksum:  row.Checksum,
			FetchedAt: row.FetchedAt,
			Bytes:     row.Bytes,
			Changed:   row.Changed,
		})
	}

	schedules, err := s.Client.SourceState.Query().
		Order(ent.Asc(sourcestate.FieldSource)).
		All(ctx)
	if err != nil {
		return nil, err
	}
	for _, row := range schedules {
		state.Sources = append(state.Sources, &livev1.SourceSchedule{
			Source:          row.Source,
			NextCheckAt:     row.NextCheckAt.UTC().Format(time.RFC3339),
			LastCheckedAt:   row.LastCheckedAt,
			LastOutcome:     row.LastOutcome,
			IntervalSeconds: int32(row.IntervalSeconds),
			Reason:          row.Reason,
		})
		if state.NextCheckAt == "" || row.NextCheckAt.UTC().Format(time.RFC3339) < state.NextCheckAt {
			state.NextCheckAt = row.NextCheckAt.UTC().Format(time.RFC3339)
		}
	}

	state.WorkerOnline = s.workerOnline(ctx)

	return state, nil
}

// workerOnline asks Postgres for a held advisory lock from the worker session.
func (s *Store) workerOnline(ctx context.Context) bool {
	if !s.Postgres {
		// SQLite runs the worker one-shot, so there is no resident process.
		return false
	}
	var count int
	err := s.DB.QueryRowContext(ctx, `
		SELECT count(*)
		FROM pg_locks l
		JOIN pg_stat_activity a ON a.pid = l.pid
		WHERE l.locktype = 'advisory' AND a.application_name = 'live-worker'
	`).Scan(&count)
	if err != nil {
		s.Log.Warn("worker liveness query failed", "error", err)
		return false
	}
	if count > 0 {
		var worker string
		_ = s.DB.QueryRowContext(ctx, `
			SELECT COALESCE(a.usename, 'worker')
			FROM pg_locks l
			JOIN pg_stat_activity a ON a.pid = l.pid
			WHERE l.locktype = 'advisory' AND a.application_name = 'live-worker'
			LIMIT 1
		`).Scan(&worker)
		return true
	}
	return false
}

func formatNillable(t *time.Time) string {
	if t == nil || t.IsZero() {
		return ""
	}
	return t.UTC().Format(time.RFC3339)
}
