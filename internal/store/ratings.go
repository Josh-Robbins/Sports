package store

import (
	"context"
	"encoding/json"
	"strconv"
	"strings"

	"github.com/covalentdesigns/ncaa-live/internal/ent"
	"github.com/covalentdesigns/ncaa-live/internal/ent/teamstat"

	livev1 "github.com/covalentdesigns/ncaa-live/gen/go/live/v1"
)

// These constants mirror worker/src/live_worker/model.py. Do not tune one side
// alone. The client uses the same formula to price a user's bracket path.
const (
	ratingSOSWeight  = 12.0
	ratingFormWeight = 1.2
)

// teamRatings exposes one strength value per team in the bracket. It lets the
// browser price any matchup the user builds, not just the model's projected one.
func (s *Store) teamRatings(ctx context.Context, season int, games []*ent.Game) ([]*livev1.TeamRating, error) {
	teamIDs := map[string]int64{}
	for _, game := range games {
		if game.TeamAName != "" && game.TeamATeamID != 0 {
			teamIDs[strings.ToLower(game.TeamAName)] = game.TeamATeamID
		}
		if game.TeamBName != "" && game.TeamBTeamID != 0 {
			teamIDs[strings.ToLower(game.TeamBName)] = game.TeamBTeamID
		}
	}

	stats, err := s.Client.TeamStat.Query().
		Where(teamstat.SeasonEQ(season)).
		Order(ent.Asc(teamstat.FieldTeamName)).
		All(ctx)
	if err != nil {
		return nil, err
	}

	out := make([]*livev1.TeamRating, 0, len(stats))
	for _, stat := range stats {
		teamID := teamIDs[strings.ToLower(stat.TeamName)]
		if teamID == 0 {
			continue
		}
		var values map[string]any
		if err := json.Unmarshal([]byte(stat.ValuesJSON), &values); err != nil {
			continue
		}
		strength, ok := strengthFromValues(values)
		if !ok {
			continue
		}
		out = append(out, &livev1.TeamRating{
			TeamId:   teamID,
			Name:     stat.TeamName,
			Strength: round4(strength),
		})
	}
	return out, nil
}

func strengthFromValues(values map[string]any) (float64, bool) {
	offense, ok := numeric(values["overall_efficiency"])
	if !ok {
		return 0, false
	}
	defense, ok := numeric(values["opponent_efficiency"])
	if !ok {
		return 0, false
	}
	sos := 0.5
	if value, ok := numeric(values["sos"]); ok {
		sos = value
	}
	form := 0
	if record, ok := values["last_ten_games_record"].(string); ok {
		wins, _, _ := strings.Cut(record, "-")
		if parsed, err := strconv.Atoi(strings.TrimSpace(wins)); err == nil {
			form = parsed - 5
			if form < -5 {
				form = -5
			}
			if form > 5 {
				form = 5
			}
		}
	}
	strength := (offense - defense) + (sos-0.5)*ratingSOSWeight + float64(form)*ratingFormWeight
	return strength, true
}

func numeric(value any) (float64, bool) {
	switch typed := value.(type) {
	case float64:
		return typed, true
	case int:
		return float64(typed), true
	case json.Number:
		parsed, err := typed.Float64()
		return parsed, err == nil
	case string:
		parsed, err := strconv.ParseFloat(strings.TrimSpace(typed), 64)
		return parsed, err == nil
	default:
		return 0, false
	}
}
