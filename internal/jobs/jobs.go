package jobs

import (
	"context"
	"encoding/json"
	"fmt"

	"github.com/covalentdesigns/ncaa-live/internal/ent"
	"github.com/covalentdesigns/ncaa-live/internal/ent/job"
)

// Enqueuer inserts work for the Python worker and wakes it on Postgres.
type Enqueuer struct {
	Client   *ent.Client
	Postgres bool
}

// Enqueue records a job and notifies the worker.
func (e *Enqueuer) Enqueue(ctx context.Context, kind string, payload map[string]any) (*ent.Job, error) {
	encoded := "{}"
	if len(payload) > 0 {
		raw, err := json.Marshal(payload)
		if err != nil {
			return nil, fmt.Errorf("encode job payload: %w", err)
		}
		encoded = string(raw)
	}

	tx, err := e.Client.Tx(ctx)
	if err != nil {
		return nil, err
	}
	defer tx.Rollback()
	row, err := tx.Job.Create().
		SetKind(kind).
		SetPayloadJSON(encoded).
		SetStatus("queued").
		Save(ctx)
	if err != nil {
		return nil, err
	}

	if e.Postgres {
		if _, err := tx.ExecContext(ctx, `SELECT pg_notify('live_jobs', $1)`, fmt.Sprint(row.ID)); err != nil {
			return nil, fmt.Errorf("notify worker: %w", err)
		}
	}
	if err := tx.Commit(); err != nil {
		return nil, err
	}

	return row, nil
}

// HasOpen reports whether a queued or running job of this kind exists.
func (e *Enqueuer) HasOpen(ctx context.Context, kind string) (bool, error) {
	return e.Client.Job.Query().
		Where(job.KindEQ(kind), job.StatusIn("queued", "running")).
		Exist(ctx)
}

// HasOpenSource reports whether a queued or running job of this kind exists for
// one source. Jobs without a source count as the default source, the same way
// the worker reads them.
func (e *Enqueuer) HasOpenSource(ctx context.Context, kind, source string) (bool, error) {
	payloads, err := e.Client.Job.Query().
		Where(job.KindEQ(kind), job.StatusIn("queued", "running")).
		Select(job.FieldPayloadJSON).
		Strings(ctx)
	if err != nil {
		return false, err
	}
	for _, raw := range payloads {
		var payload struct {
			Source string `json:"source"`
		}
		if err := json.Unmarshal([]byte(raw), &payload); err != nil {
			continue
		}
		jobSource := payload.Source
		if jobSource == "" {
			jobSource = "ncaa-bracket"
		}
		if jobSource == source || jobSource == "all" {
			return true, nil
		}
	}
	return false, nil
}
