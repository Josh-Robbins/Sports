package api

import (
	"context"
	"errors"
	"time"

	"connectrpc.com/connect"

	"github.com/covalentdesigns/ncaa-live/internal/auth"
	"github.com/covalentdesigns/ncaa-live/internal/ent"
	"github.com/covalentdesigns/ncaa-live/internal/hub"
	"github.com/covalentdesigns/ncaa-live/internal/jobs"
	"github.com/covalentdesigns/ncaa-live/internal/ratelimit"
	"github.com/covalentdesigns/ncaa-live/internal/store"
	"github.com/covalentdesigns/ncaa-live/internal/streams"

	livev1 "github.com/covalentdesigns/ncaa-live/gen/go/live/v1"
)

// requireAccount rejects anonymous callers on the read surface.
func requireAccount(ctx context.Context) error {
	if !auth.IsAuthenticated(ctx) {
		return connect.NewError(connect.CodeUnauthenticated, errors.New("sign in required"))
	}
	return nil
}

// BoardServer serves the signed-in read surface.
type BoardServer struct {
	Store *store.Store
}

// GetBoard returns the synchronized board.
func (s *BoardServer) GetBoard(ctx context.Context, req *connect.Request[livev1.GetBoardRequest]) (*connect.Response[livev1.GetBoardResponse], error) {
	if err := requireAccount(ctx); err != nil {
		return nil, err
	}
	board, err := s.Store.Board(ctx, int(req.Msg.Season))
	if err != nil {
		return nil, connect.NewError(connect.CodeInternal, err)
	}
	return connect.NewResponse(&livev1.GetBoardResponse{Board: board}), nil
}

// GetGame returns one game with its bracket neighbors.
func (s *BoardServer) GetGame(ctx context.Context, req *connect.Request[livev1.GetGameRequest]) (*connect.Response[livev1.GetGameResponse], error) {
	if err := requireAccount(ctx); err != nil {
		return nil, err
	}
	if req.Msg.BracketId <= 0 {
		return nil, connect.NewError(connect.CodeInvalidArgument, errors.New("bracket_id is required"))
	}
	game, earlier, later, err := s.Store.GameDetail(ctx, int(req.Msg.Season), int(req.Msg.BracketId))
	if err != nil {
		if ent.IsNotFound(err) {
			return nil, connect.NewError(connect.CodeNotFound, errors.New("game not found"))
		}
		return nil, connect.NewError(connect.CodeInternal, err)
	}
	return connect.NewResponse(&livev1.GetGameResponse{Game: game, Earlier: earlier, Later: later}), nil
}

// GetNews returns the newest headlines with headline-tone scores.
func (s *BoardServer) GetNews(ctx context.Context, req *connect.Request[livev1.GetNewsRequest]) (*connect.Response[livev1.GetNewsResponse], error) {
	if err := requireAccount(ctx); err != nil {
		return nil, err
	}
	limit := int(req.Msg.Limit)
	if limit <= 0 {
		limit = 40
	}
	news, err := s.Store.News(ctx, int(req.Msg.Season), limit)
	if err != nil {
		return nil, connect.NewError(connect.CodeInternal, err)
	}
	return connect.NewResponse(news), nil
}

// GetModelSummary returns out-of-sample metrics.
func (s *BoardServer) GetModelSummary(ctx context.Context, req *connect.Request[livev1.GetModelSummaryRequest]) (*connect.Response[livev1.GetModelSummaryResponse], error) {
	if err := requireAccount(ctx); err != nil {
		return nil, err
	}
	summary, err := s.Store.ModelSummary(ctx, int(req.Msg.Season))
	if err != nil {
		return nil, connect.NewError(connect.CodeInternal, err)
	}
	return connect.NewResponse(&livev1.GetModelSummaryResponse{Summary: summary}), nil
}

// OpsServer serves the operator surface.
type OpsServer struct {
	Store *store.Store
	Jobs  *jobs.Enqueuer
}

// GetOpsState returns jobs, runs and schedules. It requires an operator session.
func (s *OpsServer) GetOpsState(ctx context.Context, _ *connect.Request[livev1.GetOpsStateRequest]) (*connect.Response[livev1.GetOpsStateResponse], error) {
	if !auth.IsOperator(ctx) {
		return nil, connect.NewError(connect.CodePermissionDenied, errors.New("operator session required"))
	}
	state, err := s.Store.Ops(ctx, true)
	if err != nil {
		return nil, connect.NewError(connect.CodeInternal, err)
	}
	return connect.NewResponse(&livev1.GetOpsStateResponse{State: state}), nil
}

// ingestSources lists the source names the worker accepts.
var ingestSources = map[string]bool{
	"ncaa-bracket": true,
	"ncaa-stats":   true,
	"espn-news":    true,
	"all":          true,
}

// TriggerIngest queues a source refresh.
func (s *OpsServer) TriggerIngest(ctx context.Context, req *connect.Request[livev1.TriggerIngestRequest]) (*connect.Response[livev1.JobResponse], error) {
	if err := s.requireOperator(ctx, req.Header()); err != nil {
		return nil, err
	}
	if !ingestSources[req.Msg.Source] {
		return nil, connect.NewError(connect.CodeInvalidArgument, errors.New("source must be ncaa-bracket, ncaa-stats, espn-news or all"))
	}
	job, err := s.Jobs.Enqueue(ctx, "ingest", map[string]any{
		"source": req.Msg.Source,
		"full":   req.Msg.Full,
	})
	if err != nil {
		return nil, connect.NewError(connect.CodeInternal, err)
	}
	return connect.NewResponse(&livev1.JobResponse{Job: jobView(job)}), nil
}

// TriggerModel queues a model run.
func (s *OpsServer) TriggerModel(ctx context.Context, req *connect.Request[livev1.TriggerModelRequest]) (*connect.Response[livev1.JobResponse], error) {
	if err := s.requireOperator(ctx, req.Header()); err != nil {
		return nil, err
	}
	season, err := s.Store.LatestSeason(ctx)
	if err != nil {
		return nil, connect.NewError(connect.CodeInternal, err)
	}
	job, err := s.Jobs.Enqueue(ctx, "model", map[string]any{"season": season})
	if err != nil {
		return nil, connect.NewError(connect.CodeInternal, err)
	}
	return connect.NewResponse(&livev1.JobResponse{Job: jobView(job)}), nil
}

func (s *OpsServer) requireOperator(ctx context.Context, header interface{ Get(string) string }) error {
	if !auth.IsOperator(ctx) {
		return connect.NewError(connect.CodePermissionDenied, errors.New("operator session required"))
	}
	if header.Get(auth.HeaderName) != "1" {
		return connect.NewError(connect.CodePermissionDenied, errors.New("missing request header"))
	}
	return nil
}

// AuthServer owns operator and visitor sessions.
type AuthServer struct {
	Auth    *auth.Manager
	Store   *store.Store
	Limiter *ratelimit.Limiter
}

// GetSession reports whether the caller is signed in.
func (s *AuthServer) GetSession(ctx context.Context, _ *connect.Request[livev1.GetSessionRequest]) (*connect.Response[livev1.GetSessionResponse], error) {
	view := &livev1.Session{OperatorConfigured: s.Auth.Enabled()}
	if session, ok := auth.CurrentSession(ctx); ok {
		view.Operator = session.Operator
		view.UserId = session.UserID
		view.Email = session.Email
		view.Name = session.Name
		view.ExpiresAt = session.Expires.UTC().Format(time.RFC3339)
	}
	return connect.NewResponse(&livev1.GetSessionResponse{Session: view}), nil
}

// Login checks the operator password and sets the session cookie.
func (s *AuthServer) Login(ctx context.Context, req *connect.Request[livev1.LoginRequest]) (*connect.Response[livev1.LoginResponse], error) {
	if req.Header().Get(auth.HeaderName) != "1" {
		return nil, connect.NewError(connect.CodePermissionDenied, errors.New("missing request header"))
	}
	limitKey := operatorLimitKey(ctx)
	if err := s.requireNotBlocked(limitKey); err != nil {
		return nil, err
	}
	if !s.Auth.Enabled() {
		return nil, connect.NewError(connect.CodeFailedPrecondition, errors.New("operator login is not configured"))
	}
	if !s.Auth.CheckPassword(req.Msg.Password) {
		s.recordFailure(limitKey)
		return nil, connect.NewError(connect.CodeUnauthenticated, errors.New("wrong password"))
	}
	s.resetFailures(limitKey)
	token, expires := s.Auth.IssueOperator()
	resp := connect.NewResponse(&livev1.LoginResponse{
		Session: &livev1.Session{
			Operator:           true,
			ExpiresAt:          expires.UTC().Format(time.RFC3339),
			Name:               "operator",
			OperatorConfigured: s.Auth.Enabled(),
		},
	})
	resp.Header().Set("Set-Cookie", s.Auth.Cookie(token, expires).String())
	return resp, nil
}

// Register creates a visitor account, hashes its password and opens a session.
func (s *AuthServer) Register(ctx context.Context, req *connect.Request[livev1.RegisterRequest]) (*connect.Response[livev1.RegisterResponse], error) {
	if req.Header().Get(auth.HeaderName) != "1" {
		return nil, connect.NewError(connect.CodePermissionDenied, errors.New("missing request header"))
	}
	if s.Store == nil {
		return nil, connect.NewError(connect.CodeFailedPrecondition, errors.New("account storage is not available"))
	}
	limitKey := registerLimitKey(ctx)
	if err := s.requireNotBlocked(limitKey); err != nil {
		return nil, err
	}
	email, err := auth.NormalizeEmail(req.Msg.Email)
	if err != nil {
		s.recordFailure(limitKey)
		return nil, connect.NewError(connect.CodeInvalidArgument, err)
	}
	name, err := auth.CleanDisplayName(req.Msg.Name, email)
	if err != nil {
		s.recordFailure(limitKey)
		return nil, connect.NewError(connect.CodeInvalidArgument, err)
	}
	if err := auth.ValidatePassword(req.Msg.Password); err != nil {
		s.recordFailure(limitKey)
		return nil, connect.NewError(connect.CodeInvalidArgument, err)
	}
	hash, err := auth.HashPassword(req.Msg.Password)
	if err != nil {
		return nil, connect.NewError(connect.CodeInternal, err)
	}
	row, err := s.Store.CreateUser(ctx, email, name, hash)
	if err != nil {
		if errors.Is(err, store.ErrEmailTaken) {
			s.recordFailure(limitKey)
			return nil, connect.NewError(connect.CodeAlreadyExists, errors.New("email is already registered"))
		}
		return nil, connect.NewError(connect.CodeInternal, err)
	}
	s.resetFailures(limitKey)
	token, expires := s.Auth.IssueUser(int64(row.ID), row.Email, row.Name)
	resp := connect.NewResponse(&livev1.RegisterResponse{Session: s.sessionForUser(row, expires)})
	resp.Header().Set("Set-Cookie", s.Auth.Cookie(token, expires).String())
	return resp, nil
}

// SignIn opens a visitor session with email and password. Unknown emails and
// wrong passwords get the same answer so the form does not reveal accounts.
func (s *AuthServer) SignIn(ctx context.Context, req *connect.Request[livev1.SignInRequest]) (*connect.Response[livev1.SignInResponse], error) {
	if req.Header().Get(auth.HeaderName) != "1" {
		return nil, connect.NewError(connect.CodePermissionDenied, errors.New("missing request header"))
	}
	if s.Store == nil {
		return nil, connect.NewError(connect.CodeFailedPrecondition, errors.New("account storage is not available"))
	}
	ipKey := signInIPLimitKey(ctx)
	email, emailErr := auth.NormalizeEmail(req.Msg.Email)
	userKey := ""
	if emailErr == nil {
		userKey = signInUserLimitKey(email)
	}
	if err := s.requireNotBlocked(ipKey, userKey); err != nil {
		return nil, err
	}
	wrong := connect.NewError(connect.CodeUnauthenticated, errors.New("wrong email or password"))
	fail := func() {
		s.recordFailure(ipKey, userKey)
	}
	if emailErr != nil || req.Msg.Password == "" {
		auth.DummyPasswordCheck(req.Msg.Password)
		fail()
		return nil, wrong
	}
	row, err := s.Store.UserByEmail(ctx, email)
	if err != nil {
		if errors.Is(err, store.ErrUserNotFound) {
			auth.DummyPasswordCheck(req.Msg.Password)
			fail()
			return nil, wrong
		}
		return nil, connect.NewError(connect.CodeInternal, err)
	}
	if !auth.CheckPasswordHash(row.PasswordHash, req.Msg.Password) {
		fail()
		return nil, wrong
	}
	s.resetFailures(ipKey, userKey)
	token, expires := s.Auth.IssueUser(int64(row.ID), row.Email, row.Name)
	resp := connect.NewResponse(&livev1.SignInResponse{Session: s.sessionForUser(row, expires)})
	resp.Header().Set("Set-Cookie", s.Auth.Cookie(token, expires).String())
	return resp, nil
}

// Logout clears the session cookie.
func (s *AuthServer) Logout(_ context.Context, req *connect.Request[livev1.LogoutRequest]) (*connect.Response[livev1.LogoutResponse], error) {
	if req.Header().Get(auth.HeaderName) != "1" {
		return nil, connect.NewError(connect.CodePermissionDenied, errors.New("missing request header"))
	}
	resp := connect.NewResponse(&livev1.LogoutResponse{Ok: true})
	resp.Header().Set("Set-Cookie", s.Auth.ClearCookie().String())
	return resp, nil
}

func (s *AuthServer) sessionForUser(row *ent.User, expires time.Time) *livev1.Session {
	return &livev1.Session{
		Operator:           false,
		UserId:             int64(row.ID),
		Email:              row.Email,
		Name:               row.Name,
		ExpiresAt:          expires.UTC().Format(time.RFC3339),
		OperatorConfigured: s.Auth.Enabled(),
	}
}

// ControlServer owns the physical stream registration.
type ControlServer struct {
	Hub     *hub.Hub
	Streams *streams.Registry
}

// OpenStream creates a stream id that the SSE handler accepts.
func (s *ControlServer) OpenStream(ctx context.Context, _ *connect.Request[livev1.OpenStreamRequest]) (*connect.Response[livev1.OpenStreamResponse], error) {
	if err := requireAccount(ctx); err != nil {
		return nil, err
	}
	id := s.Streams.Open(2 * time.Minute)
	return connect.NewResponse(&livev1.OpenStreamResponse{
		StreamId:         id,
		FromRevision:     s.Hub.LastRevision(),
		HeartbeatSeconds: 60,
	}), nil
}

// UpdateSubscriptions changes the logical scopes on an open stream.
func (s *ControlServer) UpdateSubscriptions(ctx context.Context, req *connect.Request[livev1.UpdateSubscriptionsRequest]) (*connect.Response[livev1.UpdateSubscriptionsResponse], error) {
	if err := requireAccount(ctx); err != nil {
		return nil, err
	}
	if !s.Hub.Has(req.Msg.StreamId) && !s.Streams.Valid(req.Msg.StreamId) {
		return nil, connect.NewError(connect.CodeNotFound, errors.New("unknown stream"))
	}
	topics := []string{"board"}
	for _, scope := range req.Msg.Add {
		if scope.ResourceType != "" {
			topics = append(topics, scope.ResourceType)
		}
	}
	if s.Hub.Has(req.Msg.StreamId) {
		s.Hub.SetTopics(req.Msg.StreamId, topics)
	}
	active := make([]*livev1.SubscriptionScope, 0, len(topics))
	for _, topic := range topics {
		active = append(active, &livev1.SubscriptionScope{ResourceType: topic})
	}
	return connect.NewResponse(&livev1.UpdateSubscriptionsResponse{
		Active:   active,
		Revision: s.Hub.LastRevision(),
	}), nil
}

func jobView(row *ent.Job) *livev1.JobView {
	view := &livev1.JobView{
		Id:        int64(row.ID),
		Kind:      row.Kind,
		Status:    row.Status,
		Attempts:  int32(row.Attempts),
		RunAfter:  row.RunAfter.UTC().Format(time.RFC3339),
		Error:     row.Error,
		CreatedAt: row.CreatedAt.UTC().Format(time.RFC3339),
	}
	if row.StartedAt != nil {
		view.StartedAt = row.StartedAt.UTC().Format(time.RFC3339)
	}
	if row.FinishedAt != nil {
		view.FinishedAt = row.FinishedAt.UTC().Format(time.RFC3339)
	}
	return view
}
