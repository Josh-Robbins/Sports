package store

import (
	"context"
	"time"

	"github.com/covalentdesigns/ncaa-live/internal/ent"
	"github.com/covalentdesigns/ncaa-live/internal/ent/userbracket"

	livev1 "github.com/covalentdesigns/ncaa-live/gen/go/live/v1"
)

// UserBracket returns the saved bracket for one account and season. It returns
// nil when the account has not saved a bracket for that season yet.
func (s *Store) UserBracket(ctx context.Context, userID int64, requested int) (*livev1.UserBracket, error) {
	season, err := s.resolveSeason(ctx, requested)
	if err != nil {
		return nil, err
	}
	row, err := s.Client.UserBracket.Query().
		Where(userbracket.UserIDEQ(userID), userbracket.SeasonEQ(season)).
		Only(ctx)
	if err != nil {
		if ent.IsNotFound(err) {
			return nil, nil
		}
		return nil, err
	}
	return userBracketView(row), nil
}

// SaveUserBracket inserts or replaces the account's bracket for a season.
func (s *Store) SaveUserBracket(ctx context.Context, userID int64, requested int, picksJSON string) (*livev1.UserBracket, error) {
	season, err := s.resolveSeason(ctx, requested)
	if err != nil {
		return nil, err
	}

	existing, err := s.Client.UserBracket.Query().
		Where(userbracket.UserIDEQ(userID), userbracket.SeasonEQ(season)).
		Only(ctx)
	if err != nil && !ent.IsNotFound(err) {
		return nil, err
	}

	var row *ent.UserBracket
	if existing != nil {
		row, err = s.Client.UserBracket.UpdateOneID(existing.ID).
			SetPicksJSON(picksJSON).
			Save(ctx)
	} else {
		row, err = s.Client.UserBracket.Create().
			SetUserID(userID).
			SetSeason(season).
			SetPicksJSON(picksJSON).
			Save(ctx)
		if err != nil && ent.IsConstraintError(err) {
			// Another request inserted this account and season first.
			existing, findErr := s.Client.UserBracket.Query().
				Where(userbracket.UserIDEQ(userID), userbracket.SeasonEQ(season)).
				Only(ctx)
			if findErr == nil {
				row, err = s.Client.UserBracket.UpdateOneID(existing.ID).
					SetPicksJSON(picksJSON).
					Save(ctx)
			}
		}
	}
	if err != nil {
		return nil, err
	}
	return userBracketView(row), nil
}

func userBracketView(row *ent.UserBracket) *livev1.UserBracket {
	updated := row.UpdatedAt
	if updated.IsZero() {
		updated = time.Now().UTC()
	}
	return &livev1.UserBracket{
		Season:    int32(row.Season),
		PicksJson: row.PicksJSON,
		UpdatedAt: updated.UTC().Format(time.RFC3339),
	}
}
