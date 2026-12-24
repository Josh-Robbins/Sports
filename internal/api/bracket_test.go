package api_test

import (
	"context"
	"strconv"
	"strings"
	"testing"

	"connectrpc.com/connect"

	"github.com/covalentdesigns/ncaa-live/internal/api"
	"github.com/covalentdesigns/ncaa-live/internal/auth"
	"github.com/covalentdesigns/ncaa-live/internal/ent/userbracket"

	livev1 "github.com/covalentdesigns/ncaa-live/gen/go/live/v1"
)

func registerUserContext(t *testing.T, authServer *api.AuthServer, manager *auth.Manager, email string) (context.Context, int64) {
	t.Helper()
	resp, err := authServer.Register(context.Background(), writeRequest(&livev1.RegisterRequest{
		Name:     "Bracket Fan",
		Email:    email,
		Password: "bracket-pass-123",
	}))
	if err != nil {
		t.Fatalf("register %s: %v", email, err)
	}
	ctx := cookieContext(t, manager, resp.Header().Get("Set-Cookie"))
	return ctx, resp.Msg.Session.UserId
}

func TestBracketSaveAndGetRoundTrip(t *testing.T) {
	authServer, board, _, _, manager := newAuthServers(t)
	ctx, _ := registerUserContext(t, authServer, manager, "fan@example.com")

	empty, err := board.GetBracket(ctx, connect.NewRequest(&livev1.GetBracketRequest{Season: 2026}))
	if err != nil {
		t.Fatalf("get empty bracket: %v", err)
	}
	if empty.Msg.Bracket != nil {
		t.Fatalf("new account has a bracket: %+v", empty.Msg.Bracket)
	}

	picks := `{"1":{"teamId":4,"at":"2026-03-20T11:00:00.000Z"},"3":{"teamId":9,"at":"2026-03-20T11:05:00Z"}}`
	saved, err := board.SaveBracket(ctx, writeRequest(&livev1.SaveBracketRequest{Season: 2026, PicksJson: picks}))
	if err != nil {
		t.Fatalf("save bracket: %v", err)
	}
	if saved.Msg.Bracket == nil || saved.Msg.Bracket.Season != 2026 || saved.Msg.Bracket.UpdatedAt == "" {
		t.Fatalf("unexpected save response: %+v", saved.Msg.Bracket)
	}
	if !strings.Contains(saved.Msg.Bracket.PicksJson, `"at":"2026-03-20T11:00:00Z"`) {
		t.Fatalf("timestamp was not normalized: %s", saved.Msg.Bracket.PicksJson)
	}

	got, err := board.GetBracket(ctx, connect.NewRequest(&livev1.GetBracketRequest{Season: 2026}))
	if err != nil {
		t.Fatalf("get bracket: %v", err)
	}
	if got.Msg.Bracket == nil || got.Msg.Bracket.PicksJson != saved.Msg.Bracket.PicksJson {
		t.Fatalf("round trip mismatch: got %+v, saved %+v", got.Msg.Bracket, saved.Msg.Bracket)
	}

	updated := `{"1":{"teamId":1,"at":"2026-03-20T11:10:00Z"}}`
	if _, err := board.SaveBracket(ctx, writeRequest(&livev1.SaveBracketRequest{Season: 2026, PicksJson: updated})); err != nil {
		t.Fatalf("update bracket: %v", err)
	}
	rows, err := board.Store.Client.UserBracket.Query().Where(userbracket.SeasonEQ(2026)).All(context.Background())
	if err != nil {
		t.Fatalf("count bracket rows: %v", err)
	}
	if len(rows) != 1 {
		t.Fatalf("bracket rows = %d, want 1", len(rows))
	}
	got, err = board.GetBracket(ctx, connect.NewRequest(&livev1.GetBracketRequest{Season: 2026}))
	if err != nil {
		t.Fatalf("get updated bracket: %v", err)
	}
	if !strings.Contains(got.Msg.Bracket.PicksJson, `"teamId":1`) {
		t.Fatalf("updated picks not returned: %s", got.Msg.Bracket.PicksJson)
	}
}

func TestBracketsAreIsolatedPerAccount(t *testing.T) {
	authServer, board, _, _, manager := newAuthServers(t)
	first, _ := registerUserContext(t, authServer, manager, "first@example.com")
	second, _ := registerUserContext(t, authServer, manager, "second@example.com")

	if _, err := board.SaveBracket(first, writeRequest(&livev1.SaveBracketRequest{
		Season: 2026, PicksJson: `{"1":{"teamId":2,"at":"2026-03-20T11:00:00Z"}}`,
	})); err != nil {
		t.Fatalf("save first: %v", err)
	}

	other, err := board.GetBracket(second, connect.NewRequest(&livev1.GetBracketRequest{Season: 2026}))
	if err != nil {
		t.Fatalf("get second: %v", err)
	}
	if other.Msg.Bracket != nil {
		t.Fatalf("second account saw another bracket: %+v", other.Msg.Bracket)
	}

	if _, err := board.SaveBracket(second, writeRequest(&livev1.SaveBracketRequest{
		Season: 2026, PicksJson: `{"1":{"teamId":5,"at":"2026-03-20T11:00:00Z"}}`,
	})); err != nil {
		t.Fatalf("save second: %v", err)
	}
	firstGot, _ := board.GetBracket(first, connect.NewRequest(&livev1.GetBracketRequest{Season: 2026}))
	secondGot, _ := board.GetBracket(second, connect.NewRequest(&livev1.GetBracketRequest{Season: 2026}))
	if !strings.Contains(firstGot.Msg.Bracket.PicksJson, `"teamId":2`) ||
		!strings.Contains(secondGot.Msg.Bracket.PicksJson, `"teamId":5`) {
		t.Fatalf("brackets mixed: first=%s second=%s", firstGot.Msg.Bracket.PicksJson, secondGot.Msg.Bracket.PicksJson)
	}
}

func TestBracketRequiresVisitorAccountAndHeader(t *testing.T) {
	authServer, board, _, _, manager := newAuthServers(t)

	if _, err := board.GetBracket(context.Background(), connect.NewRequest(&livev1.GetBracketRequest{Season: 2026})); connect.CodeOf(err) != connect.CodeUnauthenticated {
		t.Fatalf("anonymous get code = %v, want unauthenticated", connect.CodeOf(err))
	}
	if _, err := board.SaveBracket(context.Background(), writeRequest(&livev1.SaveBracketRequest{Season: 2026, PicksJson: "{}"})); connect.CodeOf(err) != connect.CodeUnauthenticated {
		t.Fatalf("anonymous save code = %v, want unauthenticated", connect.CodeOf(err))
	}

	operator := operatorContext(t, manager)
	if _, err := board.GetBracket(operator, connect.NewRequest(&livev1.GetBracketRequest{Season: 2026})); connect.CodeOf(err) != connect.CodePermissionDenied {
		t.Fatalf("operator get code = %v, want permission denied", connect.CodeOf(err))
	}
	if _, err := board.SaveBracket(operator, writeRequest(&livev1.SaveBracketRequest{Season: 2026, PicksJson: "{}"})); connect.CodeOf(err) != connect.CodePermissionDenied {
		t.Fatalf("operator save code = %v, want permission denied", connect.CodeOf(err))
	}

	userCtx, _ := registerUserContext(t, authServer, manager, "fan@example.com")
	noHeader := connect.NewRequest(&livev1.SaveBracketRequest{Season: 2026, PicksJson: "{}"})
	if _, err := board.SaveBracket(userCtx, noHeader); connect.CodeOf(err) != connect.CodePermissionDenied {
		t.Fatalf("save without header code = %v, want permission denied", connect.CodeOf(err))
	}
}

func TestBracketRejectsBadPayloads(t *testing.T) {
	authServer, board, _, _, manager := newAuthServers(t)
	ctx, _ := registerUserContext(t, authServer, manager, "fan@example.com")

	// Build a valid JSON map with more picks than allowed.
	var many strings.Builder
	many.WriteString("{")
	for i := 1; i <= 201; i++ {
		if i > 1 {
			many.WriteString(",")
		}
		many.WriteString(`"` + strconv.Itoa(i) + `":{"teamId":1,"at":"2026-03-20T11:00:00Z"}`)
	}
	many.WriteString("}")

	cases := map[string]string{
		"not json":       `{oops`,
		"bad game id":    `{"0":{"teamId":1,"at":"2026-03-20T11:00:00Z"}}`,
		"bad team id":    `{"1":{"teamId":0,"at":"2026-03-20T11:00:00Z"}}`,
		"bad timestamp":  `{"1":{"teamId":1,"at":"yesterday"}}`,
		"too many picks": many.String(),
		"oversized body": `{"1":{"teamId":1,"at":"` + strings.Repeat("x", 70*1024) + `"}}`,
	}

	for name, payload := range cases {
		_, err := board.SaveBracket(ctx, writeRequest(&livev1.SaveBracketRequest{Season: 2026, PicksJson: payload}))
		if connect.CodeOf(err) != connect.CodeInvalidArgument {
			t.Errorf("%s: code = %v, want invalid argument", name, connect.CodeOf(err))
		}
	}

	// Empty input is a valid empty bracket.
	resp, err := board.SaveBracket(ctx, writeRequest(&livev1.SaveBracketRequest{Season: 2026, PicksJson: ""}))
	if err != nil {
		t.Fatalf("empty bracket: %v", err)
	}
	if resp.Msg.Bracket == nil || resp.Msg.Bracket.PicksJson != "{}" {
		t.Fatalf("empty bracket response = %+v", resp.Msg.Bracket)
	}
}
