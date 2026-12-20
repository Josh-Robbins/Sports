package jobs

import (
	"context"
	"database/sql"
	"encoding/json"
	"fmt"

	"github.com/covalentdesigns/ncaa-live/internal/ent"
	"github.com/covalentdesigns/ncaa-live/internal/ent/job"
)

// Enqueuer inserts work for the Python worker and wakes it on Postgres.
type Enqueuer struct {
	Client   *ent.Client
	DB       *sql.DB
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

	row, err := e.Client.Job.Create().
		SetKind(kind).
		SetPayloadJSON(encoded).
		SetStatus("queued").
		Save(ctx)
	if err != nil {
		return nil, err
	}

	if e.Postgres {
		if _, err := e.DB.ExecContext(ctx, `SELECT pg_notify('live_jobs', $1)`, fmt.Sprint(row.ID)); err != nil {
			// The job row is durable; the worker's startup scan still finds it.
			return row, nil
		}
	}

	return row, nil
}

// HasOpen reports whether a queued or running job of this kind exists.
func (e *Enqueuer) HasOpen(ctx context.Context, kind string) (bool, error) {
	return e.Client.Job.Query().
		Where(job.KindEQ(kind), job.StatusIn("queued", "running")).
		Exist(ctx)
}
