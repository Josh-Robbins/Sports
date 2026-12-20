package store

import (
	"context"
	"encoding/json"
	"fmt"
	"math"
	"strconv"
	"time"

	"github.com/covalentdesigns/ncaa-live/internal/ent"
	"github.com/covalentdesigns/ncaa-live/internal/ent/game"
	"github.com/covalentdesigns/ncaa-live/internal/ent/modeloutput"
	"github.com/covalentdesigns/ncaa-live/internal/ent/outbox"
	"github.com/covalentdesigns/ncaa-live/internal/ent/prediction"
	"github.com/covalentdesigns/ncaa-live/internal/ent/team"
	"github.com/covalentdesigns/ncaa-live/internal/ent/teamstat"
	"github.com/covalentdesigns/ncaa-live/internal/ent/tournament"
	"github.com/covalentdesigns/ncaa-live/internal/events"
	"github.com/covalentdesigns/ncaa-live/internal/hub"

	livev1 "github.com/covalentdesigns/ncaa-live/gen/go/live/v1"
)

// Worker payloads use a versioned JSON contract. See docs/worker-contract.md.

type modelOutputPayload struct {
	SchemaVersion int               `json:"schema_version"`
	Kind          string            `json:"kind"`
	Season        int               `json:"season"`
	ModelVersion  string            `json:"model_version"`
	GeneratedAt   string            `json:"generated_at"`
	Games         []predictedGame   `json:"games"`
	Stats         []teamStatPayload `json:"team_stats"`
}

type predictedGame struct {
	BracketID      int      `json:"bracket_id"`
	TeamATeamID    int64    `json:"team_a_team_id"`
	TeamAName      string   `json:"team_a_name"`
	TeamASeed      int      `json:"team_a_seed"`
	TeamBTeamID    int64    `json:"team_b_team_id"`
	TeamBName      string   `json:"team_b_name"`
	TeamBSeed      int      `json:"team_b_seed"`
	WinnerTeamID   int64    `json:"winner_team_id"`
	WinnerName     string   `json:"winner_name"`
	WinProbability float64  `json:"win_probability"`
	Factors        []string `json:"factors"`
	Summary        string   `json:"summary"`
	Projected      bool     `json:"projected"`
}

type teamStatPayload struct {
	TeamName string         `json:"team_name"`
	Values   map[string]any `json:"values"`
	AsOf     string         `json:"as_of"`
}

type bracketPayload struct {
	SchemaVersion  int            `json:"schema_version"`
	Kind           string         `json:"kind"`
	Season         int            `json:"season"`
	NCAASeasonYear int            `json:"ncaa_season_year"`
	Title          string         `json:"title"`
	GeneratedAt    string         `json:"generated_at"`
	Games          []bracketEntry `json:"games"`
}

type bracketEntry struct {
	BracketID        int    `json:"bracket_id"`
	NextBracketID    int    `json:"next_bracket_id"`
	SlotInNext       int    `json:"slot_in_next"`
	RoundNumber      int    `json:"round_number"`
	RoundLabel       string `json:"round_label"`
	Region           string `json:"region"`
	Status           string `json:"status"`
	StateLabel       string `json:"state_label"`
	StartsAt         string `json:"starts_at"`
	Venue            string `json:"venue"`
	TeamATeamID      int64  `json:"team_a_team_id"`
	TeamAName        string `json:"team_a_name"`
	TeamASeed        int    `json:"team_a_seed"`
	TeamAScore       int    `json:"team_a_score"`
	TeamBTeamID      int64  `json:"team_b_team_id"`
	TeamBName        string `json:"team_b_name"`
	TeamBSeed        int    `json:"team_b_seed"`
	TeamBScore       int    `json:"team_b_score"`
	OfficialWinnerID int64  `json:"official_winner_team_id"`
	StateIsOfficial  bool   `json:"state_is_official"`
}

// ApplyPendingOutputs applies every worker payload that has not been applied.
func (s *Store) ApplyPendingOutputs(ctx context.Context) (int, error) {
	rows, err := s.Client.ModelOutput.Query().
		Where(modeloutput.AppliedAtIsNil()).
		Order(ent.Asc(modeloutput.FieldID)).
		All(ctx)
	if err != nil {
		return 0, err
	}

	applied := 0
	for _, row := range rows {
		if err := s.ApplyOutput(ctx, row); err != nil {
			s.Log.Error("apply worker output", "output_id", row.ID, "error", err)
			continue
		}
		applied++
	}
	return applied, nil
}

// ApplyOutput validates one payload and writes the domain state.
func (s *Store) ApplyOutput(ctx context.Context, out *ent.ModelOutput) error {
	var probe struct {
		SchemaVersion int    `json:"schema_version"`
		Kind          string `json:"kind"`
		Season        int    `json:"season"`
	}
	if err := json.Unmarshal([]byte(out.PayloadJSON), &probe); err != nil {
		return s.failOutput(ctx, out, fmt.Errorf("decode payload: %w", err))
	}
	if probe.SchemaVersion != 1 {
		return s.failOutput(ctx, out, fmt.Errorf("unsupported schema_version %d", probe.SchemaVersion))
	}
	if probe.Season <= 0 {
		return s.failOutput(ctx, out, fmt.Errorf("payload has no season"))
	}

	switch probe.Kind {
	case "model":
		return s.applyModel(ctx, out, probe.Season)
	case "bracket":
		return s.applyBracket(ctx, out, probe.Season)
	case "stats":
		return s.applyStats(ctx, out, probe.Season)
	case "news":
		return s.applyNews(ctx, out)
	default:
		return s.failOutput(ctx, out, fmt.Errorf("unknown payload kind %q", probe.Kind))
	}
}

func (s *Store) applyModel(ctx context.Context, out *ent.ModelOutput, season int) error {
	var payload modelOutputPayload
	if err := json.Unmarshal([]byte(out.PayloadJSON), &payload); err != nil {
		return s.failOutput(ctx, out, fmt.Errorf("decode model payload: %w", err))
	}
	if len(payload.Games) == 0 {
		return s.failOutput(ctx, out, fmt.Errorf("model payload has no games"))
	}

	tx, err := s.Client.Tx(ctx)
	if err != nil {
		return err
	}

	run, err := tx.ModelRun.Create().
		SetSeason(season).
		SetStartedAt(time.Now().UTC().Format(time.RFC3339)).
		SetFinishedAt(time.Now().UTC().Format(time.RFC3339)).
		SetOutcome("applied").
		SetModelVersion(payload.ModelVersion).
		SetPredictions(len(payload.Games)).
		Save(ctx)
	if err != nil {
		_ = tx.Rollback()
		return err
	}

	now := time.Now().UTC()
	changed := false

	for _, g := range payload.Games {
		if g.BracketID <= 0 || g.WinnerName == "" {
			_ = tx.Rollback()
			return fmt.Errorf("game %d has no winner", g.BracketID)
		}
		if g.WinProbability < 0 || g.WinProbability > 1 {
			_ = tx.Rollback()
			return fmt.Errorf("game %d probability %.3f is outside 0..1", g.BracketID, g.WinProbability)
		}

		factors := g.Factors
		if factors == nil {
			factors = []string{}
		}
		encodedFactors, _ := json.Marshal(factors)

		row, err := tx.Game.Query().
			Where(game.SeasonEQ(season), game.BracketIDEQ(g.BracketID)).
			Only(ctx)
		if err != nil {
			if ent.IsNotFound(err) {
				continue
			}
			_ = tx.Rollback()
			return err
		}

		// Keep the pregame call for a finished game. It is the only honest
		// input for the metric page.
		keepPregame := false
		if row.Status == "final" && row.StartsAt != "" {
			if started, parseErr := time.Parse(time.RFC3339, row.StartsAt); parseErr == nil {
				rows, qErr := tx.Prediction.Query().
					Where(prediction.SeasonEQ(season), prediction.BracketIDEQ(g.BracketID)).
					Order(ent.Asc(prediction.FieldCreatedAt)).
					All(ctx)
				if qErr == nil {
					for _, existing := range rows {
						if existing.CreatedAt.Before(started) {
							keepPregame = true
							break
						}
					}
				}
			}
		}

		if !keepPregame {
			rows, qErr := tx.Prediction.Query().
				Where(prediction.SeasonEQ(season), prediction.BracketIDEQ(g.BracketID)).
				Order(ent.Desc(prediction.FieldCreatedAt)).
				All(ctx)
			if qErr != nil {
				_ = tx.Rollback()
				return qErr
			}
			if len(rows) > 0 {
				if _, err := tx.Prediction.UpdateOneID(rows[0].ID).
					SetRunID(int64(run.ID)).
					SetWinnerTeamID(g.WinnerTeamID).
					SetWinnerName(g.WinnerName).
					SetWinProbability(g.WinProbability).
					SetModelVersion(payload.ModelVersion).
					SetCreatedAt(now).
					SetOfficialWinnerTeamID(0).
					Save(ctx); err != nil {
					_ = tx.Rollback()
					return err
				}
			} else if _, err := tx.Prediction.Create().
				SetSeason(season).
				SetBracketID(g.BracketID).
				SetRunID(int64(run.ID)).
				SetWinnerTeamID(g.WinnerTeamID).
				SetWinnerName(g.WinnerName).
				SetWinProbability(g.WinProbability).
				SetModelVersion(payload.ModelVersion).
				SetCreatedAt(now).
				Save(ctx); err != nil {
				_ = tx.Rollback()
				return err
			}
		}

		if keepPregame {
			// A finished game keeps the call that was made before tip-off. Do not
			// overwrite the visible projection with a postgame rerun.
			if !row.HasPrediction {
				if _, err := tx.Game.UpdateOneID(row.ID).SetHasPrediction(true).Save(ctx); err != nil {
					_ = tx.Rollback()
					return err
				}
			}
			continue
		}

		if math.Abs(row.WinProbability-g.WinProbability) > 1e-9 ||
			row.PredictedWinnerTeamID != g.WinnerTeamID ||
			row.TeamAName != g.TeamAName ||
			row.TeamBName != g.TeamBName {
			changed = true
		}

		update := tx.Game.UpdateOneID(row.ID).
			SetPredictedWinnerTeamID(g.WinnerTeamID).
			SetWinProbability(g.WinProbability).
			SetFactorsJSON(string(encodedFactors)).
			SetSummary(g.Summary).
			SetHasPrediction(true)

		if g.Projected {
			update = update.
				SetTeamATeamID(g.TeamATeamID).
				SetTeamAName(g.TeamAName).
				SetTeamASeed(g.TeamASeed).
				SetTeamBTeamID(g.TeamBTeamID).
				SetTeamBName(g.TeamBName).
				SetTeamBSeed(g.TeamBSeed).
				SetProjected(true)
		}

		if changed {
			update = update.SetRevision(row.Revision + 1)
		}

		if _, err := update.Save(ctx); err != nil {
			_ = tx.Rollback()
			return err
		}
	}

	if err := tx.Commit(); err != nil {
		return err
	}

	if err := s.evaluateSeason(ctx, season); err != nil {
		return err
	}

	if _, err := s.Client.ModelOutput.UpdateOneID(out.ID).
		SetAppliedAt(time.Now()).
		Save(ctx); err != nil {
		return err
	}

	if !changed {
		return nil
	}

	if err := s.bumpRevision(ctx, season); err != nil {
		return err
	}
	return s.emitBoard(ctx, season)
}

func (s *Store) applyBracket(ctx context.Context, out *ent.ModelOutput, season int) error {
	var payload bracketPayload
	if err := json.Unmarshal([]byte(out.PayloadJSON), &payload); err != nil {
		return s.failOutput(ctx, out, fmt.Errorf("decode bracket payload: %w", err))
	}
	if len(payload.Games) == 0 {
		return s.failOutput(ctx, out, fmt.Errorf("bracket payload has no games"))
	}

	seen := map[int]bool{}
	for _, entry := range payload.Games {
		if entry.BracketID <= 0 || seen[entry.BracketID] {
			return s.failOutput(ctx, out, fmt.Errorf("duplicate or invalid bracket_id %d", entry.BracketID))
		}
		seen[entry.BracketID] = true
		if entry.RoundNumber < 1 || entry.RoundNumber > 8 {
			return s.failOutput(ctx, out, fmt.Errorf("game %d has bad round %d", entry.BracketID, entry.RoundNumber))
		}
	}

	tx, err := s.Client.Tx(ctx)
	if err != nil {
		return err
	}

	tour, err := tx.Tournament.Query().Where(tournament.SeasonEQ(season)).Only(ctx)
	if ent.IsNotFound(err) {
		tour, err = tx.Tournament.Create().
			SetSeason(season).
			SetTitle(payload.Title).
			SetNcaaSeasonYear(payload.NCAASeasonYear).
			Save(ctx)
	}
	if err != nil {
		_ = tx.Rollback()
		return err
	}

	if _, err := tx.Game.Delete().Where(game.SeasonEQ(season)).Exec(ctx); err != nil {
		_ = tx.Rollback()
		return err
	}
	if _, err := tx.Prediction.Delete().Where(prediction.SeasonEQ(season)).Exec(ctx); err != nil {
		_ = tx.Rollback()
		return err
	}

	for _, entry := range payload.Games {
		if _, err := tx.Game.Create().
			SetTournamentID(tour.ID).
			SetSeason(season).
			SetBracketID(entry.BracketID).
			SetNextBracketID(entry.NextBracketID).
			SetSlotInNext(entry.SlotInNext).
			SetRoundNumber(entry.RoundNumber).
			SetRoundLabel(entry.RoundLabel).
			SetRegion(entry.Region).
			SetStatus(entry.Status).
			SetStateLabel(entry.StateLabel).
			SetStartsAt(entry.StartsAt).
			SetVenue(entry.Venue).
			SetTeamATeamID(entry.TeamATeamID).
			SetTeamAName(entry.TeamAName).
			SetTeamASeed(entry.TeamASeed).
			SetTeamAScore(entry.TeamAScore).
			SetTeamBTeamID(entry.TeamBTeamID).
			SetTeamBName(entry.TeamBName).
			SetTeamBSeed(entry.TeamBSeed).
			SetTeamBScore(entry.TeamBScore).
			SetOfficialWinnerTeamID(entry.OfficialWinnerID).
			SetStateIsOfficial(entry.StateIsOfficial).
			Save(ctx); err != nil {
			_ = tx.Rollback()
			return err
		}
	}

	if err := upsertTeams(ctx, tx, payload.Games); err != nil {
		_ = tx.Rollback()
		return err
	}

	if _, err := tx.Tournament.UpdateOneID(tour.ID).
		SetTitle(payload.Title).
		SetNcaaSeasonYear(payload.NCAASeasonYear).
		SetRevision(tour.Revision + 1).
		Save(ctx); err != nil {
		_ = tx.Rollback()
		return err
	}

	if err := tx.Commit(); err != nil {
		return err
	}

	if _, err := s.Client.ModelOutput.UpdateOneID(out.ID).
		SetAppliedAt(time.Now()).
		Save(ctx); err != nil {
		return err
	}

	if err := s.emitBoard(ctx, season); err != nil {
		return err
	}
	return s.enqueueModel(ctx, season)
}

func (s *Store) applyStats(ctx context.Context, out *ent.ModelOutput, season int) error {
	var payload modelOutputPayload
	if err := json.Unmarshal([]byte(out.PayloadJSON), &payload); err != nil {
		return s.failOutput(ctx, out, fmt.Errorf("decode stats payload: %w", err))
	}

	changed, err := s.upsertStats(ctx, season, payload.Stats)
	if err != nil {
		return s.failOutput(ctx, out, err)
	}

	if _, err := s.Client.ModelOutput.UpdateOneID(out.ID).
		SetAppliedAt(time.Now()).
		Save(ctx); err != nil {
		return err
	}

	if changed {
		return s.enqueueModel(ctx, season)
	}
	return nil
}

func (s *Store) upsertStats(ctx context.Context, season int, stats []teamStatPayload) (bool, error) {
	changed := false
	for _, stat := range stats {
		if stat.TeamName == "" {
			continue
		}
		encoded, err := json.Marshal(stat.Values)
		if err != nil {
			return false, err
		}
		asOf := stat.AsOf
		if asOf == "" {
			asOf = time.Now().UTC().Format(time.RFC3339)
		}

		existing, err := s.Client.TeamStat.Query().
			Where(teamstat.SeasonEQ(season), teamstat.TeamNameEQ(stat.TeamName)).
			Only(ctx)
		if err != nil && !ent.IsNotFound(err) {
			return false, err
		}
		if existing == nil {
			if _, err := s.Client.TeamStat.Create().
				SetSeason(season).
				SetTeamName(stat.TeamName).
				SetValuesJSON(string(encoded)).
				SetAsOf(asOf).
				Save(ctx); err != nil {
				return false, err
			}
			changed = true
			continue
		}
		if existing.ValuesJSON == string(encoded) {
			continue
		}
		if _, err := s.Client.TeamStat.UpdateOneID(existing.ID).
			SetValuesJSON(string(encoded)).
			SetAsOf(asOf).
			Save(ctx); err != nil {
			return false, err
		}
		changed = true
	}
	return changed, nil
}

func upsertTeams(ctx context.Context, tx *ent.Tx, games []bracketEntry) error {
	names := map[string]bool{}
	for _, entry := range games {
		if entry.TeamAName != "" {
			names[entry.TeamAName] = true
		}
		if entry.TeamBName != "" {
			names[entry.TeamBName] = true
		}
	}
	for name := range names {
		exists, err := tx.Team.Query().Where(team.NameEQ(name)).Exist(ctx)
		if err != nil {
			return err
		}
		if exists {
			continue
		}
		if _, err := tx.Team.Create().SetName(name).Save(ctx); err != nil {
			return err
		}
	}
	return nil
}

// evaluateSeason scores each stored prediction against the official result.
// Only predictions created before the game started count, so the metrics stay
// out of sample.
func (s *Store) evaluateSeason(ctx context.Context, season int) error {
	games, err := s.Client.Game.Query().
		Where(game.SeasonEQ(season), game.StatusEQ("final")).
		All(ctx)
	if err != nil {
		return err
	}

	for _, g := range games {
		if g.OfficialWinnerTeamID == 0 {
			continue
		}
		if g.StartsAt == "" {
			// Without a tip-off time there is no way to prove the call was pregame.
			continue
		}
		rows, err := s.Client.Prediction.Query().
			Where(prediction.SeasonEQ(season), prediction.BracketIDEQ(g.BracketID)).
			Order(ent.Asc(prediction.FieldCreatedAt)).
			All(ctx)
		if err != nil {
			return err
		}

		var chosen *ent.Prediction
		for _, row := range rows {
			if g.StartsAt != "" {
				started, parseErr := time.Parse(time.RFC3339, g.StartsAt)
				if parseErr == nil && !row.CreatedAt.Before(started) {
					continue
				}
			}
			chosen = row
			break
		}
		if chosen == nil {
			continue
		}
		if chosen.Correct != nil {
			continue
		}

		correct := chosen.WinnerTeamID == g.OfficialWinnerTeamID
		p := chosen.WinProbability
		if !correct {
			p = 1 - p
		}
		brier := math.Pow(chosen.WinProbability, 2)
		if correct {
			brier = math.Pow(1-chosen.WinProbability, 2)
		}
		logLoss := -math.Log(math.Max(1e-9, p))

		if _, err := s.Client.Prediction.UpdateOneID(chosen.ID).
			SetOfficialWinnerTeamID(g.OfficialWinnerTeamID).
			SetCorrect(correct).
			SetBrier(round4(brier)).
			SetLogLoss(round4(logLoss)).
			Save(ctx); err != nil {
			return err
		}
	}
	return nil
}

func (s *Store) enqueueModel(ctx context.Context, season int) error {
	if s.Jobs == nil {
		return nil
	}
	open, err := s.Jobs.HasOpen(ctx, "model")
	if err != nil {
		return err
	}
	if open {
		return nil
	}
	_, err = s.Jobs.Enqueue(ctx, "model", map[string]any{"season": season})
	return err
}

func (s *Store) bumpRevision(ctx context.Context, season int) error {
	tour, err := s.Client.Tournament.Query().Where(tournament.SeasonEQ(season)).Only(ctx)
	if err != nil {
		return err
	}
	_, err = s.Client.Tournament.UpdateOneID(tour.ID).
		SetRevision(tour.Revision + 1).
		Save(ctx)
	return err
}

func (s *Store) failOutput(ctx context.Context, out *ent.ModelOutput, cause error) error {
	s.Log.Error("worker output rejected", "output_id", out.ID, "error", cause)
	_, err := s.Client.ModelOutput.UpdateOneID(out.ID).
		SetAppliedAt(time.Now()).
		Save(ctx)
	if err != nil {
		return err
	}
	return cause
}

// emitBoard publishes the board once and records the event in the outbox.
func (s *Store) emitBoard(ctx context.Context, season int) error {
	board, err := s.Board(ctx, season)
	if err != nil {
		return err
	}
	event, err := buildBoardEvent(board)
	if err != nil {
		return err
	}

	row, err := s.Client.Outbox.Create().
		SetEventID(event.ID).
		SetResourceType(event.ResourceType).
		SetResourceID(event.ResourceID).
		SetRevision(event.Revision).
		SetPayloadJSON(string(event.Data)).
		Save(ctx)
	if err != nil {
		return err
	}

	s.Hub.Publish(event)

	if _, err := s.Client.Outbox.UpdateOneID(row.ID).
		SetPublishedAt(time.Now()).
		Save(ctx); err != nil {
		return err
	}
	return nil
}

// FlushOutbox republishes rows left behind by a crash.
func (s *Store) FlushOutbox(ctx context.Context) (int, error) {
	rows, err := s.Client.Outbox.Query().
		Where(outbox.PublishedAtIsNil(), outbox.AttemptsLT(5)).
		Order(ent.Asc(outbox.FieldID)).
		Limit(50).
		All(ctx)
	if err != nil {
		return 0, err
	}

	published := 0
	for _, row := range rows {
		s.Hub.Publish(hub.Event{
			ID:           row.EventID,
			Kind:         int32(livev1.EventKind_EVENT_KIND_SNAPSHOT),
			ResourceType: row.ResourceType,
			ResourceID:   row.ResourceID,
			Revision:     row.Revision,
			Data:         []byte(row.PayloadJSON),
			Timestamp:    row.CreatedAt.UTC().Format(time.RFC3339Nano),
		})
		if _, err := s.Client.Outbox.UpdateOneID(row.ID).
			SetPublishedAt(time.Now()).
			Save(ctx); err != nil {
			return published, err
		}
		published++
	}
	return published, nil
}

func buildBoardEvent(board *livev1.Board) (hub.Event, error) {
	data, err := json.Marshal(board)
	if err != nil {
		return hub.Event{}, err
	}
	return hub.Event{
		ID:           events.NewID(),
		Kind:         int32(livev1.EventKind_EVENT_KIND_SNAPSHOT),
		ResourceType: "board",
		ResourceID:   strconv.Itoa(int(board.Season)),
		Revision:     board.Revision,
		Data:         data,
		Timestamp:    time.Now().UTC().Format(time.RFC3339Nano),
	}, nil
}
