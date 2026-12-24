package api_test

import (
	"context"
	"errors"
	"net/http"
	"net/http/httptest"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"connectrpc.com/connect"

	"github.com/covalentdesigns/ncaa-live/internal/api"
	"github.com/covalentdesigns/ncaa-live/internal/auth"
	"github.com/covalentdesigns/ncaa-live/internal/db"
	"github.com/covalentdesigns/ncaa-live/internal/ent"
	"github.com/covalentdesigns/ncaa-live/internal/ent/user"
	"github.com/covalentdesigns/ncaa-live/internal/hub"
	"github.com/covalentdesigns/ncaa-live/internal/ratelimit"
	"github.com/covalentdesigns/ncaa-live/internal/store"
	"github.com/covalentdesigns/ncaa-live/internal/streams"

	livev1 "github.com/covalentdesigns/ncaa-live/gen/go/live/v1"
)

func newAuthServers(t *testing.T) (*api.AuthServer, *api.BoardServer, *api.ControlServer, *ent.Client, *auth.Manager) {
	t.Helper()
	ctx := context.Background()
	dsn := "file:" + filepath.Join(t.TempDir(), "auth-test.db") + "?_fk=1"
	client, sqlDB, err := db.Open(ctx, dsn)
	if err != nil {
		t.Fatalf("open database: %v", err)
	}
	t.Cleanup(func() {
		_ = sqlDB.Close()
		_ = client.Close()
	})
	manager := auth.New("test-key", "operator-secret", false)
	boardStore := &store.Store{Client: client, DB: sqlDB}
	limiter := ratelimit.New(ratelimit.Policy{
		Failures: 5,
		Window:   15 * time.Minute,
		Block:    5 * time.Minute,
		MaxKeys:  1000,
	})
	return &api.AuthServer{Auth: manager, Store: boardStore, Limiter: limiter},
		&api.BoardServer{Store: boardStore},
		&api.ControlServer{Hub: hub.New(8), Streams: streams.New()},
		client,
		manager
}

func cookieContext(t *testing.T, manager *auth.Manager, setCookie string) context.Context {
	t.Helper()
	header := http.Header{}
	header.Add("Set-Cookie", setCookie)
	response := &http.Response{Header: header}
	cookies := response.Cookies()
	if len(cookies) == 0 {
		t.Fatal("response did not set a cookie")
	}
	req := httptest.NewRequest(http.MethodPost, "/", nil)
	req.AddCookie(cookies[0])

	var ctx context.Context
	handler := manager.Middleware(http.HandlerFunc(func(_ http.ResponseWriter, r *http.Request) {
		ctx = r.Context()
	}))
	handler.ServeHTTP(httptest.NewRecorder(), req)
	return ctx
}

func writeRequest[T any](msg *T) *connect.Request[T] {
	req := connect.NewRequest(msg)
	req.Header().Set(auth.HeaderName, "1")
	return req
}

func TestRegisterCreatesHashedAccountAndSession(t *testing.T) {
	authServer, _, _, client, manager := newAuthServers(t)

	resp, err := authServer.Register(context.Background(), writeRequest(&livev1.RegisterRequest{
		Name:     "  Casey  Fan ",
		Email:    " Casey@Example.com ",
		Password: "bracket-pass-123",
	}))
	if err != nil {
		t.Fatalf("register: %v", err)
	}
	if resp.Msg.Session == nil || resp.Msg.Session.Email != "casey@example.com" || resp.Msg.Session.Name != "Casey Fan" {
		t.Fatalf("unexpected session: %+v", resp.Msg.Session)
	}
	if resp.Msg.Session.UserId == 0 || resp.Msg.Session.Operator {
		t.Fatalf("unexpected session flags: %+v", resp.Msg.Session)
	}

	row, err := client.User.Query().Where(user.EmailEQ("casey@example.com")).Only(context.Background())
	if err != nil {
		t.Fatalf("load user: %v", err)
	}
	if row.PasswordHash == "bracket-pass-123" || !strings.HasPrefix(row.PasswordHash, "$2") {
		t.Fatalf("password was not hashed with bcrypt: %q", row.PasswordHash)
	}
	if strings.Contains(row.String(), "bracket-pass-123") {
		t.Fatal("user string leaked the password")
	}

	ctx := cookieContext(t, manager, resp.Header().Get("Set-Cookie"))
	if !auth.IsAuthenticated(ctx) || auth.IsOperator(ctx) {
		t.Fatal("registered session should be a visitor session")
	}
	session, err := authServer.GetSession(ctx, connect.NewRequest(&livev1.GetSessionRequest{}))
	if err != nil {
		t.Fatalf("get session: %v", err)
	}
	if session.Msg.Session == nil || session.Msg.Session.Email != "casey@example.com" || session.Msg.Session.UserId != resp.Msg.Session.UserId {
		t.Fatalf("unexpected session response: %+v", session.Msg.Session)
	}
}

func TestRegisterRejectsDuplicateEmail(t *testing.T) {
	authServer, _, _, _, _ := newAuthServers(t)
	input := &livev1.RegisterRequest{Name: "Fan", Email: "fan@example.com", Password: "bracket-pass-123"}
	if _, err := authServer.Register(context.Background(), writeRequest(input)); err != nil {
		t.Fatalf("first register: %v", err)
	}
	_, err := authServer.Register(context.Background(), writeRequest(&livev1.RegisterRequest{
		Name: "Other", Email: "FAN@example.com", Password: "another-pass-123",
	}))
	if connect.CodeOf(err) != connect.CodeAlreadyExists {
		t.Fatalf("duplicate register code = %v, want already exists", connect.CodeOf(err))
	}
}

func TestRegisterValidatesInput(t *testing.T) {
	authServer, _, _, _, _ := newAuthServers(t)
	cases := map[string]*livev1.RegisterRequest{
		"bad email":      {Name: "Fan", Email: "not-an-email", Password: "bracket-pass-123"},
		"short password": {Name: "Fan", Email: "a@example.com", Password: "short"},
		"long password":  {Name: "Fan", Email: "b@example.com", Password: strings.Repeat("x", 73)},
		"long name":      {Name: strings.Repeat("n", 81), Email: "c@example.com", Password: "bracket-pass-123"},
	}
	for name, input := range cases {
		_, err := authServer.Register(context.Background(), writeRequest(input))
		if connect.CodeOf(err) != connect.CodeInvalidArgument {
			t.Errorf("%s: code = %v, want invalid argument", name, connect.CodeOf(err))
		}
	}
}

func TestRegisterAndSignInRequireCSRFHeader(t *testing.T) {
	authServer, _, _, _, _ := newAuthServers(t)
	register := connect.NewRequest(&livev1.RegisterRequest{Name: "Fan", Email: "fan@example.com", Password: "bracket-pass-123"})
	if _, err := authServer.Register(context.Background(), register); connect.CodeOf(err) != connect.CodePermissionDenied {
		t.Fatalf("register without header: code = %v, want permission denied", connect.CodeOf(err))
	}
	signIn := connect.NewRequest(&livev1.SignInRequest{Email: "fan@example.com", Password: "bracket-pass-123"})
	if _, err := authServer.SignIn(context.Background(), signIn); connect.CodeOf(err) != connect.CodePermissionDenied {
		t.Fatalf("sign in without header: code = %v, want permission denied", connect.CodeOf(err))
	}
}

func TestSignInChecksPasswordAndHidesUnknownEmail(t *testing.T) {
	authServer, _, _, _, manager := newAuthServers(t)
	if _, err := authServer.Register(context.Background(), writeRequest(&livev1.RegisterRequest{
		Name: "Fan", Email: "fan@example.com", Password: "bracket-pass-123",
	})); err != nil {
		t.Fatalf("register: %v", err)
	}

	_, wrongErr := authServer.SignIn(context.Background(), writeRequest(&livev1.SignInRequest{
		Email: "fan@example.com", Password: "wrong-password",
	}))
	if connect.CodeOf(wrongErr) != connect.CodeUnauthenticated {
		t.Fatalf("wrong password code = %v, want unauthenticated", connect.CodeOf(wrongErr))
	}
	_, missingErr := authServer.SignIn(context.Background(), writeRequest(&livev1.SignInRequest{
		Email: "nobody@example.com", Password: "wrong-password",
	}))
	if connect.CodeOf(missingErr) != connect.CodeUnauthenticated {
		t.Fatalf("unknown email code = %v, want unauthenticated", connect.CodeOf(missingErr))
	}
	if connect.CodeOf(wrongErr) != connect.CodeOf(missingErr) || wrongErr.Error() != missingErr.Error() {
		t.Fatalf("login errors differ: %q vs %q", wrongErr, missingErr)
	}

	resp, err := authServer.SignIn(context.Background(), writeRequest(&livev1.SignInRequest{
		Email: " FAN@example.com ", Password: "bracket-pass-123",
	}))
	if err != nil {
		t.Fatalf("sign in: %v", err)
	}
	ctx := cookieContext(t, manager, resp.Header().Get("Set-Cookie"))
	if !auth.IsAuthenticated(ctx) || auth.IsOperator(ctx) {
		t.Fatal("sign in did not set a visitor session")
	}
	session, err := authServer.GetSession(ctx, connect.NewRequest(&livev1.GetSessionRequest{}))
	if err != nil || session.Msg.Session == nil || session.Msg.Session.Email != "fan@example.com" {
		t.Fatalf("unexpected session after sign in: %+v, err=%v", session, err)
	}
}

func TestOperatorSessionStaysSeparate(t *testing.T) {
	authServer, board, control, _, manager := newAuthServers(t)
	ctx := operatorContext(t, manager)
	session, err := authServer.GetSession(ctx, connect.NewRequest(&livev1.GetSessionRequest{}))
	if err != nil {
		t.Fatalf("get session: %v", err)
	}
	if !session.Msg.Session.Operator || session.Msg.Session.Name != "operator" {
		t.Fatalf("unexpected operator session: %+v", session.Msg.Session)
	}
	// Operators can open the board and stream control as well.
	if _, err := board.GetBoard(ctx, connect.NewRequest(&livev1.GetBoardRequest{})); err != nil {
		t.Fatalf("operator get board: %v", err)
	}
	if _, err := control.OpenStream(ctx, connect.NewRequest(&livev1.OpenStreamRequest{})); err != nil {
		t.Fatalf("operator open stream: %v", err)
	}
	login, err := authServer.Login(context.Background(), writeRequest(&livev1.LoginRequest{Password: "operator-secret"}))
	if err != nil || !login.Msg.Session.Operator {
		t.Fatalf("operator login: %+v, err=%v", login, err)
	}
}

func TestReadSurfaceAndStreamsRequireSignIn(t *testing.T) {
	_, board, control, _, manager := newAuthServers(t)
	anonymous := context.Background()
	if _, err := board.GetBoard(anonymous, connect.NewRequest(&livev1.GetBoardRequest{})); connect.CodeOf(err) != connect.CodeUnauthenticated {
		t.Fatalf("anonymous board code = %v, want unauthenticated", connect.CodeOf(err))
	}
	if _, err := board.GetNews(anonymous, connect.NewRequest(&livev1.GetNewsRequest{})); connect.CodeOf(err) != connect.CodeUnauthenticated {
		t.Fatalf("anonymous news code = %v, want unauthenticated", connect.CodeOf(err))
	}
	if _, err := board.GetModelSummary(anonymous, connect.NewRequest(&livev1.GetModelSummaryRequest{})); connect.CodeOf(err) != connect.CodeUnauthenticated {
		t.Fatalf("anonymous model code = %v, want unauthenticated", connect.CodeOf(err))
	}
	if _, err := control.OpenStream(anonymous, connect.NewRequest(&livev1.OpenStreamRequest{})); connect.CodeOf(err) != connect.CodeUnauthenticated {
		t.Fatalf("anonymous stream code = %v, want unauthenticated", connect.CodeOf(err))
	}

	// A visitor session opens the board but not the operator surface.
	token, expires := manager.IssueUser(1, "fan@example.com", "Fan")
	req := httptest.NewRequest(http.MethodPost, "/", nil)
	req.AddCookie(manager.Cookie(token, expires))
	var userCtx context.Context
	handler := manager.Middleware(http.HandlerFunc(func(_ http.ResponseWriter, r *http.Request) {
		userCtx = r.Context()
	}))
	handler.ServeHTTP(httptest.NewRecorder(), req)
	if _, err := board.GetBoard(userCtx, connect.NewRequest(&livev1.GetBoardRequest{})); err != nil {
		t.Fatalf("visitor get board: %v", err)
	}
	if _, err := control.OpenStream(userCtx, connect.NewRequest(&livev1.OpenStreamRequest{})); err != nil {
		t.Fatalf("visitor open stream: %v", err)
	}
	ops := &api.OpsServer{Store: board.Store}
	if _, err := ops.GetOpsState(userCtx, connect.NewRequest(&livev1.GetOpsStateRequest{})); connect.CodeOf(err) != connect.CodePermissionDenied {
		t.Fatalf("visitor ops state code = %v, want permission denied", connect.CodeOf(err))
	}
	if _, err := ops.GetOpsState(context.Background(), connect.NewRequest(&livev1.GetOpsStateRequest{})); connect.CodeOf(err) != connect.CodePermissionDenied {
		t.Fatalf("anonymous ops state code = %v, want permission denied", connect.CodeOf(err))
	}
}

func TestTamperedSessionCookieIsRejected(t *testing.T) {
	_, _, _, _, manager := newAuthServers(t)
	token, _ := manager.IssueUser(1, "fan@example.com", "Fan")
	tampered := token[:len(token)-1] + "x"
	req := httptest.NewRequest(http.MethodPost, "/", nil)
	req.AddCookie(&http.Cookie{Name: auth.CookieName, Value: tampered})
	var ctx context.Context
	handler := manager.Middleware(http.HandlerFunc(func(_ http.ResponseWriter, r *http.Request) {
		ctx = r.Context()
	}))
	handler.ServeHTTP(httptest.NewRecorder(), req)
	if auth.IsAuthenticated(ctx) {
		t.Fatal("tampered cookie was accepted")
	}
}

func TestStoreCreateUserReportsDuplicate(t *testing.T) {
	_, board, _, _, _ := newAuthServers(t)
	if _, err := board.Store.CreateUser(context.Background(), "dup@example.com", "Dup", "hash"); err != nil {
		t.Fatalf("create user: %v", err)
	}
	_, err := board.Store.CreateUser(context.Background(), "dup@example.com", "Dup", "hash")
	if !errors.Is(err, store.ErrEmailTaken) {
		t.Fatalf("duplicate create error = %v, want ErrEmailTaken", err)
	}
}
