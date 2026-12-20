package db

import (
	"context"
	"database/sql"
	"fmt"
	"os"
	"path/filepath"
	"strings"
	"time"

	"entgo.io/ent/dialect"
	entsql "entgo.io/ent/dialect/sql"

	"github.com/covalentdesigns/ncaa-live/internal/ent"
	_ "github.com/lib/pq"
	_ "modernc.org/sqlite"
)

// Open connects Ent to the database selected by the DSN and returns the raw
// handle too, because the queue uses Postgres-only features.
func Open(ctx context.Context, dsn string) (*ent.Client, *sql.DB, error) {
	isPostgres := strings.HasPrefix(dsn, "postgres://") || strings.HasPrefix(dsn, "postgresql://")

	var (
		sqlDB *sql.DB
		err   error
	)

	if isPostgres {
		sqlDB, err = sql.Open("postgres", dsn)
		if err != nil {
			return nil, nil, fmt.Errorf("open postgres: %w", err)
		}
		sqlDB.SetMaxOpenConns(20)
		sqlDB.SetMaxIdleConns(10)
		sqlDB.SetConnMaxLifetime(30 * time.Minute)
	} else {
		path := strings.TrimPrefix(dsn, "file:")
		if base, _, found := strings.Cut(path, "?"); found {
			path = base
		}
		if dir := filepath.Dir(path); dir != "." && dir != "" {
			if err := os.MkdirAll(dir, 0o755); err != nil {
				return nil, nil, fmt.Errorf("create sqlite directory: %w", err)
			}
		}
		sqlDB, err = sql.Open("sqlite", strings.TrimPrefix(dsn, "file:"))
		if err != nil {
			return nil, nil, fmt.Errorf("open sqlite: %w", err)
		}
		// One writer keeps SQLite out of lock contention.
		sqlDB.SetMaxOpenConns(1)
	}

	sqlDB.SetConnMaxIdleTime(5 * time.Minute)

	driverName := dialect.Postgres
	if !isPostgres {
		driverName = dialect.SQLite
	}

	client := ent.NewClient(ent.Driver(entsql.OpenDB(driverName, sqlDB)))
	if err := client.Schema.Create(ctx); err != nil {
		_ = client.Close()
		return nil, nil, fmt.Errorf("create schema: %w", err)
	}

	return client, sqlDB, nil
}
