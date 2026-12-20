package store

import (
	"context"
	"database/sql"
	"encoding/json"
	"log/slog"
	"math"
	"sort"
	"strings"
	"time"

	"github.com/covalentdesigns/ncaa-live/internal/ent"
	"github.com/covalentdesigns/ncaa-live/internal/ent/game"
	"github.com/covalentdesigns/ncaa-live/internal/ent/modelrun"
	"github.com/covalentdesigns/ncaa-live/internal/ent/prediction"
	"github.com/covalentdesigns/ncaa-live/internal/ent/tournament"
	"github.com/covalentdesigns/ncaa-live/internal/hub"
	"github.com/covalentdesigns/ncaa-live/internal/jobs"

	livev1 "github.com/covalentdesigns/ncaa-live/gen/go/live/v1"
)

var regionOrder = []string{"East", "West", "South", "Midwest"}

// Store owns all reads and the apply path for worker output.
type Store struct {
	Client      *ent.Client
	DB          *sql.DB
	Hub         *hub.Hub
	Log         *slog.Logger
	Season      int
	Postgres    bool
	SnapshotDir string
	Jobs        *jobs.Enqueuer
}

// LatestSeason returns the newest season, or the configured default.
func (s *Store) LatestSeason(ctx context.Context) (int, error) {
	row, err := s.Client.Tournament.Query().Order(ent.Desc(tournament.FieldSeason)).First(ctx)
	if err != nil {
		if ent.IsNotFound(err) {
			return s.Season, nil
		}
		return 0, err
	}
	return row.Season, nil
}

// Board assembles the whole synchronized read model.
func (s *Store) Board(ctx context.Context, requested int) (*livev1.Board, error) {
	season, err := s.resolveSeason(ctx, requested)
	if err != nil {
		return nil, err
	}

	row, err := s.Client.Tournament.Query().Where(tournament.SeasonEQ(season)).Only(ctx)
	if err != nil {
		if ent.IsNotFound(err) {
			return &livev1.Board{Season: int32(season), Title: "No tournament loaded"}, nil
		}
		return nil, err
	}

	games, err := s.Client.Game.Query().
		Where(game.SeasonEQ(season)).
		Order(ent.Asc(game.FieldRoundNumber), ent.Asc(game.FieldBracketID)).
		All(ctx)
	if err != nil {
		return nil, err
	}

	predictions, err := s.latestPredictions(ctx, season)
	if err != nil {
		return nil, err
	}

	metrics, err := s.metrics(ctx, season, games, predictions)
	if err != nil {
		return nil, err
	}

	ratings, err := s.teamRatings(ctx, season, games)
	if err != nil {
		return nil, err
	}

	board := &livev1.Board{
		Season:    int32(season),
		Title:     row.Title,
		UpdatedAt: row.UpdatedAt.UTC().Format(time.RFC3339),
		Revision:  row.Revision,
		Metrics:   metrics,
		GameCount: int32(len(games)),
		Ratings:   ratings,
	}

	regions := map[string]*livev1.Region{}
	finals := map[string]*livev1.Round{}

	for _, g := range games {
		view := gameView(g, predictions[g.BracketID])
		switch {
		case g.Status == "live":
			board.LiveCount++
		case g.Status == "final":
			board.FinalCount++
		}

		if g.RoundNumber >= 5 || g.Region == "National" {
			key := roundSlug(g.RoundLabel)
			round, ok := finals[key]
			if !ok {
				round = &livev1.Round{Slug: key, Label: g.RoundLabel}
				finals[key] = round
			}
			round.Games = append(round.Games, view)
			continue
		}

		region, ok := regions[g.Region]
		if !ok {
			region = &livev1.Region{Name: g.Region}
			regions[g.Region] = region
		}
		var round *livev1.Round
		key := roundSlug(g.RoundLabel)
		for _, candidate := range region.Rounds {
			if candidate.Slug == key {
				round = candidate
				break
			}
		}
		if round == nil {
			round = &livev1.Round{Slug: key, Label: g.RoundLabel}
			region.Rounds = append(region.Rounds, round)
		}
		round.Games = append(round.Games, view)
	}

	for _, name := range orderedRegions(regions) {
		board.Regions = append(board.Regions, regions[name])
	}
	for _, key := range []string{"final-four", "championship"} {
		if round, ok := finals[key]; ok {
			board.Finals = append(board.Finals, round)
		}
	}

	return board, nil
}

// GameDetail returns one game with its bracket neighbors.
func (s *Store) GameDetail(ctx context.Context, requested int, bracketID int) (*livev1.Game, []*livev1.Game, []*livev1.Game, error) {
	season, err := s.resolveSeason(ctx, requested)
	if err != nil {
		return nil, nil, nil, err
	}

	row, err := s.Client.Game.Query().
		Where(game.SeasonEQ(season), game.BracketIDEQ(bracketID)).
		Only(ctx)
	if err != nil {
		return nil, nil, nil, err
	}

	predictions, err := s.latestPredictions(ctx, season)
	if err != nil {
		return nil, nil, nil, err
	}

	view := gameView(row, predictions[row.BracketID])

	earlier := []*livev1.Game{}
	later := []*livev1.Game{}

	feeders, err := s.Client.Game.Query().
		Where(game.SeasonEQ(season), game.NextBracketIDEQ(bracketID)).
		Order(ent.Asc(game.FieldBracketID)).
		All(ctx)
	if err == nil {
		for _, feeder := range feeders {
			earlier = append(earlier, gameView(feeder, predictions[feeder.BracketID]))
		}
	}

	if row.NextBracketID != 0 {
		next, err := s.Client.Game.Query().
			Where(game.SeasonEQ(season), game.BracketIDEQ(row.NextBracketID)).
			Only(ctx)
		if err == nil {
			later = append(later, gameView(next, predictions[next.BracketID]))
		}
	}

	return view, earlier, later, nil
}

// ModelSummary reports out-of-sample accuracy for the season.
func (s *Store) ModelSummary(ctx context.Context, requested int) (*livev1.ModelSummary, error) {
	season, err := s.resolveSeason(ctx, requested)
	if err != nil {
		return nil, err
	}

	games, err := s.Client.Game.Query().Where(game.SeasonEQ(season)).All(ctx)
	if err != nil {
		return nil, err
	}
	byID := map[int]*ent.Game{}
	for _, g := range games {
		byID[g.BracketID] = g
	}

	predictions, err := s.latestPredictions(ctx, season)
	if err != nil {
		return nil, err
	}

	summary := &livev1.ModelSummary{Season: int32(season), BaselineBrier: 0.25}
	type roundAgg struct {
		games   int
		correct int
		brier   float64
		logLoss float64
		label   string
	}
	rounds := map[int32]*roundAgg{}
	buckets := map[string]*struct {
		games     int
		predicted float64
		observed  float64
	}{}

	for bracketID, p := range predictions {
		if p.Correct == nil {
			continue
		}
		summary.EvaluatedGames++
		if *p.Correct {
			summary.CorrectPicks++
		}
		summary.Brier += p.Brier
		summary.LogLoss += p.LogLoss
		summary.ModelVersion = p.ModelVersion

		g := byID[bracketID]
		if g == nil {
			continue
		}
		agg, ok := rounds[int32(g.RoundNumber)]
		if !ok {
			agg = &roundAgg{label: g.RoundLabel}
			rounds[int32(g.RoundNumber)] = agg
		}
		agg.games++
		if *p.Correct {
			agg.correct++
		}
		agg.brier += p.Brier
		agg.logLoss += p.LogLoss

		key := calibrationLabel(p.WinProbability)
		bucket, ok := buckets[key]
		if !ok {
			bucket = &struct {
				games     int
				predicted float64
				observed  float64
			}{}
			buckets[key] = bucket
		}
		bucket.games++
		bucket.predicted += p.WinProbability
		if *p.Correct {
			bucket.observed++
		}
	}

	if summary.EvaluatedGames > 0 {
		n := float64(summary.EvaluatedGames)
		summary.Accuracy = round4(float64(summary.CorrectPicks) / n)
		summary.Brier = round4(summary.Brier / n)
		summary.LogLoss = round4(summary.LogLoss / n)
	}

	keys := make([]int32, 0, len(rounds))
	for key := range rounds {
		keys = append(keys, key)
	}
	sort.Slice(keys, func(i, j int) bool { return keys[i] < keys[j] })
	for _, key := range keys {
		agg := rounds[key]
		metric := &livev1.ModelRoundMetric{
			RoundNumber: key,
			Label:       agg.label,
			Games:       int32(agg.games),
			Correct:     int32(agg.correct),
		}
		if agg.games > 0 {
			metric.Accuracy = round4(float64(agg.correct) / float64(agg.games))
			metric.Brier = round4(agg.brier / float64(agg.games))
			metric.LogLoss = round4(agg.logLoss / float64(agg.games))
		}
		summary.Rounds = append(summary.Rounds, metric)
	}

	bucketKeys := make([]string, 0, len(buckets))
	for key := range buckets {
		bucketKeys = append(bucketKeys, key)
	}
	sort.Strings(bucketKeys)
	for _, key := range bucketKeys {
		bucket := buckets[key]
		summary.Calibration = append(summary.Calibration, &livev1.CalibrationBucket{
			Label:     key,
			Games:     int32(bucket.games),
			Predicted: round4(bucket.predicted / float64(bucket.games)),
			Observed:  round4(bucket.observed / float64(bucket.games)),
		})
	}

	runs, err := s.Client.ModelRun.Query().
		Where(modelrun.SeasonEQ(season)).
		Order(ent.Desc(modelrun.FieldStartedAt)).
		Limit(8).
		All(ctx)
	if err != nil {
		return nil, err
	}
	for index, run := range runs {
		summary.RecentRuns = append(summary.RecentRuns, &livev1.ModelRunSummary{
			Id:           int64(run.ID),
			StartedAt:    run.StartedAt,
			FinishedAt:   run.FinishedAt,
			Outcome:      run.Outcome,
			ModelVersion: run.ModelVersion,
			Predictions:  int32(run.Predictions),
		})
		if index == 0 {
			summary.LastRunAt = run.StartedAt
			// With no graded game yet, the version still comes from the run.
			if summary.ModelVersion == "" {
				summary.ModelVersion = run.ModelVersion
			}
		}
	}

	return summary, nil
}

func (s *Store) resolveSeason(ctx context.Context, requested int) (int, error) {
	if requested > 0 {
		return requested, nil
	}
	return s.LatestSeason(ctx)
}

func (s *Store) latestPredictions(ctx context.Context, season int) (map[int]*ent.Prediction, error) {
	rows, err := s.Client.Prediction.Query().
		Where(prediction.SeasonEQ(season)).
		Order(ent.Desc(prediction.FieldCreatedAt), ent.Desc(prediction.FieldID)).
		All(ctx)
	if err != nil {
		return nil, err
	}
	out := map[int]*ent.Prediction{}
	for _, row := range rows {
		if _, ok := out[row.BracketID]; ok {
			continue
		}
		out[row.BracketID] = row
	}
	return out, nil
}

func (s *Store) metrics(ctx context.Context, season int, games []*ent.Game, predictions map[int]*ent.Prediction) (*livev1.BoardMetrics, error) {
	byID := map[int]*ent.Game{}
	for _, g := range games {
		byID[g.BracketID] = g
	}

	metrics := &livev1.BoardMetrics{}
	var brier, logLoss float64
	for bracketID, p := range predictions {
		if p.Correct == nil || byID[bracketID] == nil {
			continue
		}
		metrics.EvaluatedGames++
		if *p.Correct {
			metrics.CorrectPicks++
		}
		brier += p.Brier
		logLoss += p.LogLoss
		metrics.ModelVersion = p.ModelVersion
	}
	if metrics.EvaluatedGames > 0 {
		n := float64(metrics.EvaluatedGames)
		metrics.Accuracy = round4(float64(metrics.CorrectPicks) / n)
		metrics.Brier = round4(brier / n)
		metrics.LogLoss = round4(logLoss / n)
	}

	run, err := s.Client.ModelRun.Query().
		Where(modelrun.SeasonEQ(season)).
		Order(ent.Desc(modelrun.FieldStartedAt)).
		First(ctx)
	if err == nil {
		metrics.LastRunAt = run.StartedAt
		if metrics.ModelVersion == "" {
			metrics.ModelVersion = run.ModelVersion
		}
	}

	return metrics, nil
}

func gameView(row *ent.Game, p *ent.Prediction) *livev1.Game {
	view := &livev1.Game{
		BracketId:             int32(row.BracketID),
		NextBracketId:         int32(row.NextBracketID),
		SlotInNext:            int32(row.SlotInNext),
		RoundNumber:           int32(row.RoundNumber),
		RoundLabel:            row.RoundLabel,
		Region:                row.Region,
		Status:                row.Status,
		StateLabel:            row.StateLabel,
		StateIsOfficial:       row.StateIsOfficial,
		StartsAt:              row.StartsAt,
		Venue:                 row.Venue,
		TeamA:                 teamView(row.TeamATeamID, row.TeamAName, row.TeamASeed, row.TeamAScore, row.OfficialWinnerTeamID),
		TeamB:                 teamView(row.TeamBTeamID, row.TeamBName, row.TeamBSeed, row.TeamBScore, row.OfficialWinnerTeamID),
		PredictedWinnerTeamId: row.PredictedWinnerTeamID,
		OfficialWinnerTeamId:  row.OfficialWinnerTeamID,
		WinProbability:        row.WinProbability,
		Revision:              row.Revision,
		HasPrediction:         row.HasPrediction,
		Summary:               row.Summary,
	}
	_ = json.Unmarshal([]byte(row.FactorsJSON), &view.Factors)
	if len(view.Factors) == 0 {
		view.Factors = []string{}
	}
	if p != nil {
		view.PredictedWinnerTeamId = p.WinnerTeamID
		view.WinProbability = p.WinProbability
	}
	return view
}

func teamView(teamID int64, name string, seed, score int, officialWinner int64) *livev1.GameTeam {
	return &livev1.GameTeam{
		TeamId:   teamID,
		Name:     name,
		Seed:     int32(seed),
		Score:    int32(score),
		IsWinner: officialWinner != 0 && teamID == officialWinner,
	}
}

func orderedRegions(regions map[string]*livev1.Region) []string {
	seen := map[string]bool{}
	out := []string{}
	for _, name := range regionOrder {
		if _, ok := regions[name]; ok {
			out = append(out, name)
			seen[name] = true
		}
	}
	extra := []string{}
	for name := range regions {
		if !seen[name] {
			extra = append(extra, name)
		}
	}
	sort.Strings(extra)
	return append(out, extra...)
}

func roundSlug(label string) string {
	slug := strings.ToLower(strings.TrimSpace(label))
	slug = strings.NewReplacer(" ", "-", "(", "", ")", "", "/", "-").Replace(slug)
	return slug
}

func calibrationLabel(p float64) string {
	switch {
	case p < 0.55:
		return "0.50-0.55"
	case p < 0.65:
		return "0.55-0.65"
	case p < 0.75:
		return "0.65-0.75"
	case p < 0.85:
		return "0.75-0.85"
	default:
		return "0.85+"
	}
}

func round4(v float64) float64 { return math.Round(v*10000) / 10000 }

// CurrentSeason returns the active season for handlers.
func (s *Store) CurrentSeason(ctx context.Context) int {
	season, err := s.LatestSeason(ctx)
	if err != nil {
		return s.Season
	}
	return season
}
