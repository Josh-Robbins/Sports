package api

import (
	"context"
	"encoding/json"
	"errors"
	"strconv"
	"strings"
	"time"

	"connectrpc.com/connect"

	"github.com/covalentdesigns/ncaa-live/internal/auth"

	livev1 "github.com/covalentdesigns/ncaa-live/gen/go/live/v1"
)

const (
	maxBracketJSONBytes = 64 * 1024
	maxBracketPicks     = 200
)

type bracketPick struct {
	TeamID int64  `json:"teamId"`
	At     string `json:"at"`
}

// requireUserAccount allows only registered visitor sessions. Operator sessions
// have no account row, so their bracket stays in the browser.
func requireUserAccount(ctx context.Context) (auth.Session, error) {
	session, ok := auth.CurrentSession(ctx)
	if !ok {
		return auth.Session{}, connect.NewError(connect.CodeUnauthenticated, errors.New("sign in required"))
	}
	if session.UserID <= 0 {
		return auth.Session{}, connect.NewError(connect.CodePermissionDenied, errors.New("account session required to sync brackets"))
	}
	return session, nil
}

// GetBracket returns the signed-in account's saved bracket for the season.
func (s *BoardServer) GetBracket(ctx context.Context, req *connect.Request[livev1.GetBracketRequest]) (*connect.Response[livev1.GetBracketResponse], error) {
	session, err := requireUserAccount(ctx)
	if err != nil {
		return nil, err
	}
	if req.Msg.Season < 0 {
		return nil, connect.NewError(connect.CodeInvalidArgument, errors.New("season must be positive"))
	}
	bracket, err := s.Store.UserBracket(ctx, session.UserID, int(req.Msg.Season))
	if err != nil {
		return nil, connect.NewError(connect.CodeInternal, err)
	}
	return connect.NewResponse(&livev1.GetBracketResponse{Bracket: bracket}), nil
}

// SaveBracket stores the signed-in account's picks for the season.
func (s *BoardServer) SaveBracket(ctx context.Context, req *connect.Request[livev1.SaveBracketRequest]) (*connect.Response[livev1.SaveBracketResponse], error) {
	session, err := requireUserAccount(ctx)
	if err != nil {
		return nil, err
	}
	if req.Header().Get(auth.HeaderName) != "1" {
		return nil, connect.NewError(connect.CodePermissionDenied, errors.New("missing request header"))
	}
	if req.Msg.Season < 0 {
		return nil, connect.NewError(connect.CodeInvalidArgument, errors.New("season must be positive"))
	}
	picksJSON, err := validateBracketPicks(req.Msg.PicksJson)
	if err != nil {
		return nil, connect.NewError(connect.CodeInvalidArgument, err)
	}
	bracket, err := s.Store.SaveUserBracket(ctx, session.UserID, int(req.Msg.Season), picksJSON)
	if err != nil {
		return nil, connect.NewError(connect.CodeInternal, err)
	}
	return connect.NewResponse(&livev1.SaveBracketResponse{Bracket: bracket}), nil
}

// validateBracketPicks checks the pick map and returns a canonical JSON string.
func validateBracketPicks(raw string) (string, error) {
	if len(raw) > maxBracketJSONBytes {
		return "", errors.New("bracket is too large")
	}
	raw = strings.TrimSpace(raw)
	if raw == "" {
		raw = "{}"
	}
	var picks map[string]bracketPick
	if err := json.Unmarshal([]byte(raw), &picks); err != nil {
		return "", errors.New("bracket picks are not valid JSON")
	}
	if len(picks) > maxBracketPicks {
		return "", errors.New("bracket has too many picks")
	}
	cleaned := make(map[string]bracketPick, len(picks))
	for key, pick := range picks {
		gameID, err := strconv.Atoi(key)
		if err != nil || gameID <= 0 {
			return "", errors.New("bracket pick has an invalid game id")
		}
		if pick.TeamID <= 0 {
			return "", errors.New("bracket pick has an invalid team id")
		}
		if pick.At != "" {
			parsed, err := time.Parse(time.RFC3339, pick.At)
			if err != nil {
				return "", errors.New("bracket pick has an invalid timestamp")
			}
			pick.At = parsed.UTC().Format(time.RFC3339)
		}
		cleaned[strconv.Itoa(gameID)] = pick
	}
	encoded, err := json.Marshal(cleaned)
	if err != nil {
		return "", errors.New("bracket picks could not be saved")
	}
	return string(encoded), nil
}
