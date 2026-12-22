package jobs_test

import (
	"context"
	"path/filepath"
	"testing"

	"github.com/covalentdesigns/ncaa-live/internal/db"
	"github.com/covalentdesigns/ncaa-live/internal/ent"
	"github.com/covalentdesigns/ncaa-live/internal/jobs"
)

func newEnqueuer(t *testing.T) (*jobs.Enqueuer, *ent.Client) {
	t.Helper()
	ctx := context.Background()
	dsn := "file:" + filepath.Join(t.TempDir(), "jobs-test.db") + "?_fk=1"
	client, sqlDB, err := db.Open(ctx, dsn)
	if err != nil {
		t.Fatalf("open database: %v", err)
	}
	t.Cleanup(func() {
		_ = sqlDB.Close()
		_ = client.Close()
	})
	return &jobs.Enqueuer{Client: client, DB: sqlDB}, client
}

func TestHasOpenSourceCountsOpenJobsForThatSourceOnly(t *testing.T) {
	ctx := context.Background()
	enq, client := newEnqueuer(t)

	check := func(source string, want bool) {
		t.Helper()
		open, err := enq.HasOpenSource(ctx, "ingest", source)
		if err != nil {
			t.Fatalf("HasOpenSource(%s): %v", source, err)
		}
		if open != want {
			t.Fatalf("HasOpenSource(%s) = %v, want %v", source, open, want)
		}
	}

	bracket, err := enq.Enqueue(ctx, "ingest", map[string]any{"source": "ncaa-bracket"})
	if err != nil {
		t.Fatalf("enqueue bracket: %v", err)
	}
	stats, err := enq.Enqueue(ctx, "ingest", map[string]any{"source": "ncaa-stats"})
	if err != nil {
		t.Fatalf("enqueue stats: %v", err)
	}
	if _, err := enq.Enqueue(ctx, "model", map[string]any{"season": 2026}); err != nil {
		t.Fatalf("enqueue model: %v", err)
	}

	check("ncaa-bracket", true)
	check("ncaa-stats", true)
	check("espn-news", false)

	// A running job still counts as open.
	if _, err := client.Job.UpdateOneID(bracket.ID).SetStatus("running").Save(ctx); err != nil {
		t.Fatalf("mark running: %v", err)
	}
	check("ncaa-bracket", true)

	// A finished job does not block the source.
	if _, err := client.Job.UpdateOneID(bracket.ID).SetStatus("done").Save(ctx); err != nil {
		t.Fatalf("mark done: %v", err)
	}
	check("ncaa-bracket", false)
	check("ncaa-stats", true)

	// A job with no source counts as ncaa-bracket, the worker's default.
	if _, err := client.Job.UpdateOneID(stats.ID).SetStatus("done").Save(ctx); err != nil {
		t.Fatalf("mark done: %v", err)
	}
	if _, err := enq.Enqueue(ctx, "ingest", map[string]any{}); err != nil {
		t.Fatalf("enqueue default: %v", err)
	}
	check("ncaa-bracket", true)
	check("ncaa-stats", false)
	check("espn-news", false)
}
