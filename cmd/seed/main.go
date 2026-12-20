package main

import (
	"context"
	"flag"
	"fmt"
	"log/slog"
	"os"

	"github.com/covalentdesigns/ncaa-live/internal/config"
	"github.com/covalentdesigns/ncaa-live/internal/db"
	"github.com/covalentdesigns/ncaa-live/internal/seed"
)

func main() {
	season := flag.Int("season", 2026, "season to seed")
	queueModel := flag.Bool("model", false, "queue a model job after seeding")
	flag.Parse()

	log := slog.New(slog.NewTextHandler(os.Stdout, nil))
	cfg, err := config.Load()
	if err != nil {
		log.Error("config", "error", err)
		os.Exit(1)
	}

	ctx := context.Background()
	client, _, err := db.Open(ctx, cfg.DatabaseURL)
	if err != nil {
		log.Error("database", "error", err)
		os.Exit(1)
	}
	defer client.Close()

	if err := seed.Ensure(ctx, client, *season); err != nil {
		log.Error("seed", "error", err)
		os.Exit(1)
	}
	if err := seed.EnsureSourceStates(ctx, client); err != nil {
		log.Error("seed source states", "error", err)
		os.Exit(1)
	}

	if *queueModel {
		if _, err := client.Job.Create().SetKind("model").SetPayloadJSON(fmt.Sprintf(`{"season":%d}`, *season)).Save(ctx); err != nil {
			log.Error("queue model", "error", err)
			os.Exit(1)
		}
	}

	games, _ := client.Game.Query().Count(ctx)
	stats, _ := client.TeamStat.Query().Count(ctx)
	fmt.Printf("season %d: %d games, %d team stats\n", *season, games, stats)
}
