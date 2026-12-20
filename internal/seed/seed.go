package seed

import (
	"context"
	"encoding/json"
	"fmt"
	"time"

	"github.com/covalentdesigns/ncaa-live/internal/ent"
	"github.com/covalentdesigns/ncaa-live/internal/ent/game"
	"github.com/covalentdesigns/ncaa-live/internal/ent/sourcestate"
	"github.com/covalentdesigns/ncaa-live/internal/ent/team"
	"github.com/covalentdesigns/ncaa-live/internal/ent/teamstat"
	"github.com/covalentdesigns/ncaa-live/internal/ent/tournament"
)

// Seed data is deterministic sample content. It exists so the board, model and
// ops screens can be exercised without a live NCAA feed. It is replaced by the
// first real ingest.
var regions = []string{"East", "West", "South", "Midwest"}

var schools = map[string][]string{
	"East": {
		"Duke", "Siena", "Ohio State", "TCU", "Houston", "Longwood", "Texas", "Florida",
		"Auburn", "Howard", "Kansas", "Virginia", "Purdue", "Samford", "Illinois", "Seton Hall",
	},
	"West": {
		"Gonzaga", "Norfolk State", "UCLA", "Utah State", "Arizona", "Montana", "Baylor", "Mississippi State",
		"Kentucky", "Lipscomb", "Marquette", "Yale", "Tennessee", "Charleston", "Creighton", "UC San Diego",
	},
	"South": {
		"North Carolina", "Wagner", "Iowa State", "Drake", "Michigan State", "Bryant", "Alabama", "Memphis",
		"Wisconsin", "Vermont", "Saint Mary's", "Grand Canyon", "Texas A&M", "Omaha", "Missouri", "Connecticut",
	},
	"Midwest": {
		"Michigan", "Fairleigh Dickinson", "Memphis State", "McNeese", "Clemson", "Colgate", "Iowa", "New Mexico",
		"Baylor State", "Northern Kentucky", "Oregon", "Liberty", "BYU", "Akron", "Xavier", "Murray State",
	},
}

// Round plan: games per region per round, then the national rounds.
var roundPlan = []struct {
	number int
	label  string
	perReg int
}{
	{1, "Round of 64", 8},
	{2, "Round of 32", 4},
	{3, "Sweet 16", 2},
	{4, "Elite Eight", 1},
}

// Ensure writes the sample season when it is missing.
func Ensure(ctx context.Context, client *ent.Client, season int) error {
	exists, err := client.Tournament.Query().Where(tournament.SeasonEQ(season)).Exist(ctx)
	if err != nil {
		return err
	}
	if exists {
		return nil
	}

	tx, err := client.Tx(ctx)
	if err != nil {
		return err
	}

	tour, err := tx.Tournament.Create().
		SetSeason(season).
		SetTitle(fmt.Sprintf("NCAA Men's Tournament %d", season)).
		SetNcaaSeasonYear(season - 1).
		SetRevision(1).
		Save(ctx)
	if err != nil {
		_ = tx.Rollback()
		return err
	}

	type teamRow struct {
		id   int64
		name string
		seed int
	}

	regionTeams := map[string][]teamRow{}
	for _, region := range regions {
		names := schools[region]
		rows := make([]teamRow, 0, len(names))
		for index, name := range names {
			existing, err := tx.Team.Query().Where(team.NameEQ(name)).Only(ctx)
			if err != nil && !ent.IsNotFound(err) {
				_ = tx.Rollback()
				return err
			}
			if existing == nil {
				existing, err = tx.Team.Create().SetName(name).Save(ctx)
				if err != nil {
					_ = tx.Rollback()
					return err
				}
			}
			rows = append(rows, teamRow{id: int64(existing.ID), name: name, seed: index + 1})

			values := map[string]any{
				"overall_efficiency":    round1(118.0 - float64(index+1)*1.15),
				"opponent_efficiency":   round1(91.0 + float64(index+1)*1.05),
				"last_ten_games_record": lastTen(index),
				"awp":                   round3(0.90 - float64(index+1)*0.02),
				"sos":                   round3(0.56 - float64(index+1)*0.004),
			}
			encoded, _ := json.Marshal(values)
			if _, err := tx.TeamStat.Create().
				SetSeason(season).
				SetTeamName(name).
				SetValuesJSON(string(encoded)).
				SetAsOf(time.Now().UTC().Format("2006-01-02")).
				Save(ctx); err != nil {
				_ = tx.Rollback()
				return err
			}
		}
		regionTeams[region] = rows
	}

	// Round one pairings in bracket order: 1v16, 8v9, 5v12, 4v13, 6v11, 3v14, 7v10, 2v15.
	pairings := [][2]int{{1, 16}, {8, 9}, {5, 12}, {4, 13}, {6, 11}, {3, 14}, {7, 10}, {2, 15}}
	pairingsFlat := make([]int, 0, 16)
	for _, pair := range pairings {
		pairingsFlat = append(pairingsFlat, pair[0], pair[1])
	}

	now := time.Now().UTC()
	const roundOneGap = 90 * time.Minute
	// One timeline for all thirty-two openers, from yesterday to tomorrow.
	roundOneStart := now.Add(-32 * time.Hour)
	// The game in progress is the most recent opener on that timeline.
	liveIndex := int(now.Sub(roundOneStart) / roundOneGap)
	roundOneSlot := 0

	// Build game ids per round so the next-round links stay exact.
	nextID := 1
	regionRoundIDs := map[string][][]int{} // region -> round index -> ids
	for _, region := range regions {
		rounds := make([][]int, 0, len(roundPlan))
		for _, plan := range roundPlan {
			ids := make([]int, 0, plan.perReg)
			for i := 0; i < plan.perReg; i++ {
				ids = append(ids, nextID)
				nextID++
			}
			rounds = append(rounds, ids)
		}
		regionRoundIDs[region] = rounds
	}
	finalFourIDs := []int{nextID, nextID + 1}
	nextID += 2
	championshipID := nextID
	nextID++

	gameNo := 0
	for _, region := range regions {
		rows := regionTeams[region]
		rounds := regionRoundIDs[region]
		for roundIndex, plan := range roundPlan {
			for slotIndex, id := range rounds[roundIndex] {
				gameNo++
				bracketID := id
				nextBracket := 0
				slotInNext := 0
				if roundIndex+1 < len(roundPlan) {
					nextBracket = rounds[roundIndex+1][slotIndex/2]
					slotInNext = (slotIndex % 2) + 1
				} else {
					// Regional champion feeds the Final Four.
					regionIndex := indexOf(region)
					nextBracket = finalFourIDs[regionIndex/2]
					slotInNext = (regionIndex % 2) + 1
				}

				entry := bracketEntry{
					BracketID:   bracketID,
					NextBracket: nextBracket,
					SlotInNext:  slotInNext,
					Round:       plan.number,
					Label:       plan.label,
					Region:      region,
					Status:      "scheduled",
				}

				if roundIndex == 0 {
					teamA := rows[pairingsFlat[slotIndex*2]-1]
					teamB := rows[pairingsFlat[slotIndex*2+1]-1]
					entry.TeamAName = teamA.name
					entry.TeamAID = teamA.id
					entry.TeamASeed = teamA.seed
					entry.TeamBName = teamB.name
					entry.TeamBID = teamB.id
					entry.TeamBSeed = teamB.seed
					starts := roundOneStart.Add(time.Duration(roundOneSlot) * roundOneGap)
					slot := roundOneSlot
					roundOneSlot++
					entry.StartsAt = starts.Format(time.RFC3339)

					// Status follows the clock, so a final game is never in the future.
					switch {
					case slot < liveIndex:
						entry.Status = "final"
						entry.StateLabel = "Final"
						entry.Official = true
						// Sample result: the better seed wins by a small margin.
						entry.TeamAScore = 78 - teamA.seed/2
						entry.TeamBScore = 64 + teamB.seed/2
						entry.OfficialWinner = teamA.id
					case slot == liveIndex:
						entry.Status = "live"
						entry.StateLabel = "2nd Half · 8:14"
						entry.TeamAScore = 58
						entry.TeamBScore = 54
					default:
						entry.StateLabel = "Scheduled"
					}
				} else {
					entry.StateLabel = "Awaiting results"
				}

				if _, err := tx.Game.Create().
					SetTournamentID(tour.ID).
					SetSeason(season).
					SetBracketID(entry.BracketID).
					SetNextBracketID(entry.NextBracket).
					SetSlotInNext(entry.SlotInNext).
					SetRoundNumber(entry.Round).
					SetRoundLabel(entry.Label).
					SetRegion(entry.Region).
					SetStatus(entry.Status).
					SetStateLabel(entry.StateLabel).
					SetStartsAt(entry.StartsAt).
					SetTeamATeamID(entry.TeamAID).
					SetTeamAName(entry.TeamAName).
					SetTeamASeed(entry.TeamASeed).
					SetTeamAScore(entry.TeamAScore).
					SetTeamBTeamID(entry.TeamBID).
					SetTeamBName(entry.TeamBName).
					SetTeamBSeed(entry.TeamBSeed).
					SetTeamBScore(entry.TeamBScore).
					SetOfficialWinnerTeamID(entry.OfficialWinner).
					SetStateIsOfficial(entry.Official).
					Save(ctx); err != nil {
					_ = tx.Rollback()
					return err
				}
			}
		}
	}

	// Final Four and the championship have no teams until the bracket fills.
	for index, id := range finalFourIDs {
		if _, err := tx.Game.Create().
			SetTournamentID(tour.ID).
			SetSeason(season).
			SetBracketID(id).
			SetNextBracketID(championshipID).
			SetSlotInNext(index + 1).
			SetRoundNumber(5).
			SetRoundLabel("Final Four").
			SetRegion("National").
			SetStatus("scheduled").
			SetStateLabel("Awaiting results").
			SetTeamAName("").
			SetTeamBName("").
			Save(ctx); err != nil {
			_ = tx.Rollback()
			return err
		}
	}
	if _, err := tx.Game.Create().
		SetTournamentID(tour.ID).
		SetSeason(season).
		SetBracketID(championshipID).
		SetRoundNumber(6).
		SetRoundLabel("Championship").
		SetRegion("National").
		SetStatus("scheduled").
		SetStateLabel("Awaiting results").
		SetTeamAName("").
		SetTeamBName("").
		Save(ctx); err != nil {
		_ = tx.Rollback()
		return err
	}

	for _, source := range []string{"ncaa-bracket", "ncaa-stats", "espn-news"} {
		if _, err := tx.SourceState.Create().
			SetSource(source).
			SetNextCheckAt(now.Add(6 * time.Hour)).
			SetIntervalSeconds(21600).
			SetReason("tournament idle").
			Save(ctx); err != nil {
			_ = tx.Rollback()
			return err
		}
	}

	if err := tx.Commit(); err != nil {
		return err
	}
	return nil
}

type bracketEntry struct {
	BracketID      int
	NextBracket    int
	SlotInNext     int
	Round          int
	Label          string
	Region         string
	Status         string
	StateLabel     string
	StartsAt       string
	TeamAName      string
	TeamAID        int64
	TeamASeed      int
	TeamAScore     int
	TeamBName      string
	TeamBID        int64
	TeamBSeed      int
	TeamBScore     int
	OfficialWinner int64
	Official       bool
}

func indexOf(region string) int {
	for i, name := range regions {
		if name == region {
			return i
		}
	}
	return 0
}

func lastTen(seed int) string {
	wins := 10 - (seed-1)/2
	if wins < 3 {
		wins = 3
	}
	return fmt.Sprintf("%d-%d", wins, 10-wins)
}

func round1(v float64) float64 { return float64(int(v*10)) / 10 }
func round3(v float64) float64 { return float64(int(v*1000)) / 1000 }

// EnsureSourceStates makes sure the scheduler has rows to work with.
func EnsureSourceStates(ctx context.Context, client *ent.Client) error {
	for _, source := range []string{"ncaa-bracket", "ncaa-stats", "espn-news"} {
		exists, err := client.SourceState.Query().Where(sourcestate.SourceEQ(source)).Exist(ctx)
		if err != nil {
			return err
		}
		if exists {
			continue
		}
		if _, err := client.SourceState.Create().
			SetSource(source).
			SetNextCheckAt(time.Now().Add(10 * time.Minute)).
			SetIntervalSeconds(600).
			SetReason("tournament active").
			Save(ctx); err != nil {
			return err
		}
	}
	return nil
}

var _ = teamstat.FieldSeason
var _ = game.FieldSeason
