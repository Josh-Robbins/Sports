package store_test

import (
	"context"
	"encoding/json"
	"io"
	"log/slog"
	"math"
	"path/filepath"
	"testing"
	"time"

	"github.com/covalentdesigns/ncaa-live/internal/db"
	"github.com/covalentdesigns/ncaa-live/internal/ent"
	"github.com/covalentdesigns/ncaa-live/internal/ent/game"
	"github.com/covalentdesigns/ncaa-live/internal/ent/modelrun"
	"github.com/covalentdesigns/ncaa-live/internal/ent/outbox"
	"github.com/covalentdesigns/ncaa-live/internal/ent/prediction"
	"github.com/covalentdesigns/ncaa-live/internal/ent/tournament"
	"github.com/covalentdesigns/ncaa-live/internal/hub"
	"github.com/covalentdesigns/ncaa-live/internal/jobs"
	"github.com/covalentdesigns/ncaa-live/internal/seed"
	"github.com/covalentdesigns/ncaa-live/internal/store"
)

func newTestStore(t *testing.T) (*store.Store, *ent.Client, int) {
	t.Helper()

	ctx := context.Background()
	dsn := "file:" + filepath.Join(t.TempDir(), "live-test.db") + "?_fk=1"
	client, sqlDB, err := db.Open(ctx, dsn)
	if err != nil {
		t.Fatalf("open database: %v", err)
	}
	t.Cleanup(func() {
		_ = sqlDB.Close()
		_ = client.Close()
	})

	season := 2026
	if err := seed.Ensure(ctx, client, season); err != nil {
		t.Fatalf("seed: %v", err)
	}

	st := &store.Store{
		Client:   client,
		DB:       sqlDB,
		Hub:      hub.New(16),
		Log:      slog.New(slog.NewTextHandler(io.Discard, nil)),
		Season:   season,
		Postgres: false,
		Jobs:     &jobs.Enqueuer{Client: client, DB: sqlDB},
	}
	return st, client, season
}

func gameAt(t *testing.T, client *ent.Client, season, bracketID int) *ent.Game {
	t.Helper()
	row, err := client.Game.Query().
		Where(game.SeasonEQ(season), game.BracketIDEQ(bracketID)).
		Only(context.Background())
	if err != nil {
		t.Fatalf("load game %d: %v", bracketID, err)
	}
	return row
}

func modelPayload(t *testing.T, season int, games []map[string]any) string {
	t.Helper()
	raw, err := json.Marshal(map[string]any{
		"schema_version": 1,
		"kind":           "model",
		"season":         season,
		"model_version":  "test-1",
		"generated_at":   time.Now().UTC().Format(time.RFC3339),
		"games":          games,
	})
	if err != nil {
		t.Fatalf("encode payload: %v", err)
	}
	return string(raw)
}

func predictedGame(t *testing.T, row *ent.Game, winnerID int64, winnerName string, probability float64, projected bool) map[string]any {
	t.Helper()
	return map[string]any{
		"bracket_id":      row.BracketID,
		"team_a_team_id":  row.TeamATeamID,
		"team_a_name":     row.TeamAName,
		"team_a_seed":     row.TeamASeed,
		"team_b_team_id":  row.TeamBTeamID,
		"team_b_name":     row.TeamBName,
		"team_b_seed":     row.TeamBSeed,
		"winner_team_id":  winnerID,
		"winner_name":     winnerName,
		"win_probability": probability,
		"factors":         []string{"efficiency margin", "seed position"},
		"summary":         "test projection",
		"projected":       projected,
	}
}

func applyPayload(t *testing.T, st *store.Store, season int, kind, payload string) error {
	t.Helper()
	ctx := context.Background()
	out, err := st.Client.ModelOutput.Create().
		SetJobID(1).
		SetKind(kind).
		SetSchemaVersion(1).
		SetSeason(season).
		SetPayloadJSON(payload).
		Save(ctx)
	if err != nil {
		t.Fatalf("create model output: %v", err)
	}
	return st.ApplyOutput(ctx, out)
}

func TestApplyModelOutput(t *testing.T) {
	st, client, season := newTestStore(t)
	ctx := context.Background()

	g1 := gameAt(t, client, season, 1)
	g9 := gameAt(t, client, season, 9)
	if g9.TeamAName != "" || g9.TeamBName != "" {
		t.Fatalf("game 9 should start empty, got %q vs %q", g9.TeamAName, g9.TeamBName)
	}

	// The projected game carries its own teams; the slot is empty in the DB.
	projectedGame := predictedGame(t, g9, g1.TeamATeamID, g1.TeamAName, 0.66, true)
	projectedGame["team_a_team_id"] = g1.TeamATeamID
	projectedGame["team_a_name"] = g1.TeamAName
	projectedGame["team_a_seed"] = g1.TeamASeed
	projectedGame["team_b_team_id"] = g1.TeamBTeamID
	projectedGame["team_b_name"] = g1.TeamBName
	projectedGame["team_b_seed"] = g1.TeamBSeed

	payload := modelPayload(t, season, []map[string]any{
		predictedGame(t, g1, g1.TeamATeamID, g1.TeamAName, 0.81, false),
		projectedGame,
	})

	if err := applyPayload(t, st, season, "model", payload); err != nil {
		t.Fatalf("apply model payload: %v", err)
	}

	predictions, err := client.Prediction.Query().
		Where(prediction.SeasonEQ(season), prediction.BracketIDEQ(g1.BracketID)).
		All(ctx)
	if err != nil {
		t.Fatalf("query predictions: %v", err)
	}
	if len(predictions) != 1 {
		t.Fatalf("game 1 predictions = %d, want 1", len(predictions))
	}
	if predictions[0].WinnerTeamID != g1.TeamATeamID {
		t.Fatalf("winner = %d, want %d", predictions[0].WinnerTeamID, g1.TeamATeamID)
	}
	if predictions[0].ModelVersion != "test-1" {
		t.Fatalf("model version = %q", predictions[0].ModelVersion)
	}

	after := gameAt(t, client, season, g1.BracketID)
	if !after.HasPrediction {
		t.Fatal("game 1 should have a prediction")
	}
	if math.Abs(after.WinProbability-0.81) > 1e-9 {
		t.Fatalf("game probability = %v, want 0.81", after.WinProbability)
	}

	projected := gameAt(t, client, season, g9.BracketID)
	if !projected.Projected || projected.TeamAName != g1.TeamAName {
		t.Fatalf("game 9 not filled from the projection: projected=%v name=%q", projected.Projected, projected.TeamAName)
	}

	tour, err := client.Tournament.Query().Where(tournament.SeasonEQ(season)).Only(ctx)
	if err != nil {
		t.Fatalf("query tournament: %v", err)
	}
	if tour.Revision != 2 {
		t.Fatalf("revision = %d, want 2", tour.Revision)
	}

	outboxRows, err := client.Outbox.Query().Count(ctx)
	if err != nil {
		t.Fatalf("count outbox: %v", err)
	}
	if outboxRows != 1 {
		t.Fatalf("outbox rows = %d, want 1", outboxRows)
	}

	runs, err := client.ModelRun.Query().Where(modelrun.SeasonEQ(season)).All(ctx)
	if err != nil {
		t.Fatalf("query model runs: %v", err)
	}
	if len(runs) != 1 {
		t.Fatalf("model runs = %d, want 1", len(runs))
	}
	if runs[0].Predictions != 2 {
		t.Fatalf("run predictions = %d, want 2", runs[0].Predictions)
	}

	// Applying the same numbers again is a no-op for the board: no new
	// revision and no second outbox event.
	if err := applyPayload(t, st, season, "model", payload); err != nil {
		t.Fatalf("re-apply model payload: %v", err)
	}
	tour, _ = client.Tournament.Query().Where(tournament.SeasonEQ(season)).Only(ctx)
	if tour.Revision != 2 {
		t.Fatalf("revision after duplicate = %d, want 2", tour.Revision)
	}
	outboxRows, _ = client.Outbox.Query().Where(outbox.PublishedAtIsNil()).Count(ctx)
	if outboxRows != 0 {
		t.Fatalf("unpublished outbox rows = %d, want 0", outboxRows)
	}
}

func TestApplyModelOutputRejectsOutOfRangeProbability(t *testing.T) {
	st, client, season := newTestStore(t)
	ctx := context.Background()

	g1 := gameAt(t, client, season, 1)
	payload := modelPayload(t, season, []map[string]any{
		predictedGame(t, g1, g1.TeamATeamID, g1.TeamAName, 1.5, false),
	})

	err := applyPayload(t, st, season, "model", payload)
	if err == nil {
		t.Fatal("expected an error for win_probability 1.5")
	}

	predictions, err := client.Prediction.Query().Where(prediction.SeasonEQ(season)).Count(ctx)
	if err != nil {
		t.Fatalf("count predictions: %v", err)
	}
	if predictions != 0 {
		t.Fatalf("predictions = %d, want 0", predictions)
	}

	runs, err := client.ModelRun.Query().Count(ctx)
	if err != nil {
		t.Fatalf("count model runs: %v", err)
	}
	if runs != 0 {
		t.Fatalf("model runs = %d, want 0", runs)
	}

	after := gameAt(t, client, season, g1.BracketID)
	if after.HasPrediction {
		t.Fatal("a rejected payload must not mark the game as predicted")
	}
}

func TestEvaluationUsesPregamePrediction(t *testing.T) {
	st, client, season := newTestStore(t)
	ctx := context.Background()

	g1 := gameAt(t, client, season, 1)
	if g1.Status != "final" || g1.OfficialWinnerTeamID == 0 {
		t.Fatalf("game 1 is not a finished game: status=%q winner=%d", g1.Status, g1.OfficialWinnerTeamID)
	}
	started, err := time.Parse(time.RFC3339, g1.StartsAt)
	if err != nil {
		t.Fatalf("parse starts_at %q: %v", g1.StartsAt, err)
	}

	pre, err := client.Prediction.Create().
		SetSeason(season).
		SetBracketID(g1.BracketID).
		SetWinnerTeamID(g1.OfficialWinnerTeamID).
		SetWinnerName(g1.TeamAName).
		SetWinProbability(0.8).
		SetModelVersion("test-pre").
		SetCreatedAt(started.Add(-time.Hour)).
		Save(ctx)
	if err != nil {
		t.Fatalf("create pregame prediction: %v", err)
	}

	payload := modelPayload(t, season, []map[string]any{
		predictedGame(t, g1, g1.OfficialWinnerTeamID, g1.TeamAName, 0.8, false),
	})
	if err := applyPayload(t, st, season, "model", payload); err != nil {
		t.Fatalf("apply model payload: %v", err)
	}

	var graded *ent.Prediction
	for _, row := range mustPredictions(t, client, season, g1.BracketID) {
		if row.ID == pre.ID {
			graded = row
		}
	}
	if graded == nil {
		t.Fatal("pregame prediction was replaced")
	}
	if graded.Correct == nil {
		t.Fatal("pregame prediction was not graded")
	}
	if !*graded.Correct {
		t.Fatal("pregame prediction should be correct")
	}
	if graded.OfficialWinnerTeamID != g1.OfficialWinnerTeamID {
		t.Fatalf("official winner = %d, want %d", graded.OfficialWinnerTeamID, g1.OfficialWinnerTeamID)
	}
	if math.Abs(graded.Brier-0.04) > 1e-9 {
		t.Fatalf("brier = %v, want 0.04", graded.Brier)
	}
	wantLogLoss := math.Round(-math.Log(0.8)*10000) / 10000
	if math.Abs(graded.LogLoss-wantLogLoss) > 1e-9 {
		t.Fatalf("log loss = %v, want %v", graded.LogLoss, wantLogLoss)
	}
}

func TestEvaluationSkipsPostgamePrediction(t *testing.T) {
	st, client, season := newTestStore(t)
	ctx := context.Background()

	g1 := gameAt(t, client, season, 1)
	started, err := time.Parse(time.RFC3339, g1.StartsAt)
	if err != nil {
		t.Fatalf("parse starts_at %q: %v", g1.StartsAt, err)
	}

	late, err := client.Prediction.Create().
		SetSeason(season).
		SetBracketID(g1.BracketID).
		SetWinnerTeamID(g1.OfficialWinnerTeamID).
		SetWinnerName(g1.TeamAName).
		SetWinProbability(0.9).
		SetModelVersion("test-late").
		SetCreatedAt(started.Add(10 * time.Minute)).
		Save(ctx)
	if err != nil {
		t.Fatalf("create postgame prediction: %v", err)
	}

	payload := modelPayload(t, season, []map[string]any{
		predictedGame(t, g1, g1.OfficialWinnerTeamID, g1.TeamAName, 0.9, false),
	})
	if err := applyPayload(t, st, season, "model", payload); err != nil {
		t.Fatalf("apply model payload: %v", err)
	}

	rows := mustPredictions(t, client, season, g1.BracketID)
	if len(rows) != 1 || rows[0].ID != late.ID {
		t.Fatalf("unexpected predictions %+v", rows)
	}
	if rows[0].Correct != nil {
		t.Fatal("a prediction created after tip-off must not be graded")
	}
}

func mustPredictions(t *testing.T, client *ent.Client, season, bracketID int) []*ent.Prediction {
	t.Helper()
	rows, err := client.Prediction.Query().
		Where(prediction.SeasonEQ(season), prediction.BracketIDEQ(bracketID)).
		Order(ent.Asc(prediction.FieldID)).
		All(context.Background())
	if err != nil {
		t.Fatalf("query predictions: %v", err)
	}
	return rows
}
