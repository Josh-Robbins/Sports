package store_test

import (
	"context"
	"database/sql"
	"fmt"
	"io"
	"log/slog"
	"net/url"
	"os"
	"testing"
	"time"

	"github.com/covalentdesigns/ncaa-live/internal/db"
	"github.com/covalentdesigns/ncaa-live/internal/ent/modeloutput"
	"github.com/covalentdesigns/ncaa-live/internal/hub"
	"github.com/covalentdesigns/ncaa-live/internal/jobs"
	"github.com/covalentdesigns/ncaa-live/internal/store"
	"github.com/lib/pq"
)

func TestPostgresNotifications(t *testing.T) {
	dsn := os.Getenv("LIVE_TEST_DATABASE_URL")
	if dsn == "" {
		t.Skip("LIVE_TEST_DATABASE_URL is not configured")
	}
	admin, err := sql.Open("postgres", dsn)
	if err != nil {
		t.Fatal(err)
	}
	defer admin.Close()
	schema := fmt.Sprintf("go_test_%d", time.Now().UnixNano())
	if _, err := admin.Exec("CREATE SCHEMA " + pq.QuoteIdentifier(schema)); err != nil {
		t.Fatal(err)
	}
	defer admin.Exec("DROP SCHEMA " + pq.QuoteIdentifier(schema) + " CASCADE")
	parsed, err := url.Parse(dsn)
	if err != nil {
		t.Fatal(err)
	}
	query := parsed.Query()
	query.Set("search_path", schema)
	parsed.RawQuery = query.Encode()
	dsn = parsed.String()
	ctx, cancel := context.WithCancel(context.Background())
	defer cancel()
	client, sqlDB, err := db.Open(ctx, dsn)
	if err != nil {
		t.Fatal(err)
	}
	defer client.Close()
	listener := pq.NewListener(dsn, time.Millisecond*100, time.Second, nil)
	defer listener.Close()
	if err := listener.Listen("live_jobs"); err != nil {
		t.Fatal(err)
	}
	enqueuer := &jobs.Enqueuer{Client: client, Postgres: true}
	queued, err := enqueuer.Enqueue(ctx, "ingest", map[string]any{"source": "all"})
	if err != nil {
		t.Fatal(err)
	}
	select {
	case notification := <-listener.Notify:
		if notification == nil || notification.Extra != fmt.Sprint(queued.ID) {
			t.Fatal("wrong job notification")
		}
	case <-time.After(5 * time.Second):
		t.Fatal("job notification missing")
	}
	board := &store.Store{Client: client, DB: sqlDB, Postgres: true, Hub: hub.New(8), Log: slog.New(slog.NewTextHandler(io.Discard, nil))}
	done := make(chan error, 1)
	go func() { done <- board.ListenOutputs(ctx, dsn, nil) }()
	defer func() {
		cancel()
		if err := <-done; err != nil {
			t.Error(err)
		}
	}()
	// The durable scan covers startup too, so this commit may race LISTEN safely.
	output, err := client.ModelOutput.Create().SetKind("news").SetSeason(2026).SetPayloadJSON(`{"schema_version":1,"kind":"news","season":2026,"items":[{"id":"fixture","headline":"News","url":"https://example.com"}]}`).Save(ctx)
	if err != nil {
		t.Fatal(err)
	}
	if _, err := sqlDB.ExecContext(ctx, "SELECT pg_notify('live_outputs', $1)", fmt.Sprint(output.ID)); err != nil {
		t.Fatal(err)
	}
	deadline := time.Now().Add(5 * time.Second)
	for time.Now().Before(deadline) {
		applied, err := client.ModelOutput.Query().Where(modeloutput.IDEQ(output.ID), modeloutput.AppliedAtNotNil()).Exist(ctx)
		if err != nil {
			t.Fatal(err)
		}
		if applied {
			return
		}
		time.Sleep(20 * time.Millisecond)
	}
	t.Fatal("worker output was not applied by the running API")
}
