package main

import (
	"context"
	"errors"
	"log/slog"
	"net"
	"net/http"
	"os"
	"os/signal"
	"strings"
	"syscall"
	"time"

	"github.com/covalentdesigns/ncaa-live/internal/api"
	"github.com/covalentdesigns/ncaa-live/internal/auth"
	"github.com/covalentdesigns/ncaa-live/internal/config"
	"github.com/covalentdesigns/ncaa-live/internal/db"
	"github.com/covalentdesigns/ncaa-live/internal/hub"
	"github.com/covalentdesigns/ncaa-live/internal/jobs"
	"github.com/covalentdesigns/ncaa-live/internal/ratelimit"
	"github.com/covalentdesigns/ncaa-live/internal/scheduler"
	"github.com/covalentdesigns/ncaa-live/internal/seed"
	"github.com/covalentdesigns/ncaa-live/internal/server"
	"github.com/covalentdesigns/ncaa-live/internal/sse"
	"github.com/covalentdesigns/ncaa-live/internal/store"
	"github.com/covalentdesigns/ncaa-live/internal/streams"
)

func main() {
	log := slog.New(slog.NewJSONHandler(os.Stdout, &slog.HandlerOptions{Level: slog.LevelInfo}))
	slog.SetDefault(log)

	cfg, err := config.Load()
	if err != nil {
		log.Error("config", "error", err)
		os.Exit(1)
	}

	ctx, stop := signal.NotifyContext(context.Background(), os.Interrupt, syscall.SIGTERM)
	defer stop()

	client, sqlDB, err := db.Open(ctx, cfg.DatabaseURL)
	if err != nil {
		log.Error("database", "error", err)
		os.Exit(1)
	}
	defer client.Close()

	eventHub := hub.New(256)
	enqueuer := &jobs.Enqueuer{Client: client, Postgres: cfg.IsPostgres()}
	board := &store.Store{
		Client:   client,
		DB:       sqlDB,
		Hub:      eventHub,
		Log:      log,
		Season:   cfg.Season,
		Postgres: cfg.IsPostgres(),
		Jobs:     enqueuer,
	}

	if err := seed.EnsureSourceStates(ctx, client); err != nil {
		log.Warn("seed source states", "error", err)
	}

	if applied, err := board.ApplyPendingOutputs(ctx); err != nil {
		log.Warn("apply pending outputs", "error", err)
	} else if applied > 0 {
		log.Info("applied pending worker output", "count", applied)
	}

	sessions := auth.New(cfg.SessionKey, cfg.OperatorPassword, cfg.IsProduction())
	authLimiter := ratelimit.New(ratelimit.Policy{
		Failures: 5,
		Window:   15 * time.Minute,
		Block:    5 * time.Minute,
		MaxKeys:  10000,
	})
	registry := streams.New()
	streamHandler := sse.New(eventHub, registry, log)

	plan := scheduler.New(board, enqueuer, log)
	go plan.Run(ctx)
	if cfg.IsPostgres() {
		go func() {
			if err := board.ListenOutputs(ctx, cfg.DatabaseURL, plan.Wake); err != nil {
				log.Error("output listener stopped", "error", err)
				stop()
			}
		}()
	}

	// The outbox sweep is crash recovery only. The normal path publishes inline.
	go func() {
		ticker := time.NewTicker(time.Minute)
		defer ticker.Stop()
		for {
			select {
			case <-ctx.Done():
				return
			case <-ticker.C:
				if count, err := board.FlushOutbox(ctx); err != nil {
					log.Warn("outbox sweep", "error", err)
				} else if count > 0 {
					log.Info("republished outbox rows", "count", count)
				}
			}
		}
	}()

	router := server.New(
		&api.BoardServer{Store: board},
		&api.OpsServer{Store: board, Jobs: enqueuer},
		&api.AuthServer{Auth: sessions, Store: board, Limiter: authLimiter},
		&api.ControlServer{Hub: eventHub, Streams: registry},
		sessions,
		streamHandler,
		cfg.StaticDir,
		log,
	)

	srv := &http.Server{
		Addr:              cfg.Addr,
		Handler:           router,
		ReadHeaderTimeout: 10 * time.Second,
		IdleTimeout:       120 * time.Second,
		BaseContext:       func(net.Listener) context.Context { return ctx },
	}

	go func() {
		log.Info("server listening", "addr", cfg.Addr, "database", databaseLabel(cfg.DatabaseURL))
		if err := srv.ListenAndServe(); err != nil && !errors.Is(err, http.ErrServerClosed) {
			log.Error("listen", "error", err)
			stop()
		}
	}()

	<-ctx.Done()

	shutdown, cancel := context.WithTimeout(context.Background(), 10*time.Second)
	defer cancel()
	if err := srv.Shutdown(shutdown); err != nil {
		log.Warn("shutdown", "error", err)
	}
}

func databaseLabel(dsn string) string {
	if strings.HasPrefix(dsn, "postgres://") || strings.HasPrefix(dsn, "postgresql://") {
		return "postgres"
	}
	return "sqlite"
}
