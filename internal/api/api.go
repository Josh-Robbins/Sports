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
	"github.com/covalentdesigns/ncaa-live/internal/store"
	"github.com/covalentdesigns/ncaa-live/internal/streams"

	livev1 "github.com/covalentdesigns/ncaa-live/gen/go/live/v1"
)

// BoardServer serves the public read surface.
type BoardServer struct {
	Store *store.Store
}

// GetBoard returns the synchronized board.
func (s *BoardServer) GetBoard(ctx context.Context, req *connect.Request[livev1.GetBoardRequest]) (*connect.Response[livev1.GetBoardResponse], error) {
	board, err := s.Store.Board(ctx, int(req.Msg.Season))
	if err != nil {
		return nil, connect.NewError(connect.CodeInternal, err)
	}
	return connect.NewResponse(&livev1.GetBoardResponse{Board: board}), nil
}

// GetGame returns one game with its bracket neighbors.
func (s *BoardServer) GetGame(ctx context.Context, req *connect.Request[livev1.GetGameRequest]) (*connect.Response[livev1.GetGameResponse], error) {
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

// GetOpsState returns jobs, runs and schedules. Reading is public.
func (s *OpsServer) GetOpsState(ctx context.Context, _ *connect.Request[livev1.GetOpsStateRequest]) (*connect.Response[livev1.GetOpsStateResponse], error) {
	state, err := s.Store.Ops(ctx, auth.IsOperator(ctx))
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

// AuthServer owns the operator session.
type AuthServer struct {
	Auth *auth.Manager
}

// GetSession reports whether the caller is the operator.
func (s *AuthServer) GetSession(ctx context.Context, _ *connect.Request[livev1.GetSessionRequest]) (*connect.Response[livev1.GetSessionResponse], error) {
	return connect.NewResponse(&livev1.GetSessionResponse{
		Session: &livev1.Session{
			Operator:  auth.IsOperator(ctx),
			ExpiresAt: auth.Expiry(ctx),
			Name:      "operator",
		},
	}), nil
}

// Login checks the password and sets the session cookie.
func (s *AuthServer) Login(ctx context.Context, req *connect.Request[livev1.LoginRequest]) (*connect.Response[livev1.LoginResponse], error) {
	if req.Header().Get(auth.HeaderName) != "1" {
		return nil, connect.NewError(connect.CodePermissionDenied, errors.New("missing request header"))
	}
	if !s.Auth.Enabled() {
		return nil, connect.NewError(connect.CodeFailedPrecondition, errors.New("operator login is not configured"))
	}
	if !s.Auth.CheckPassword(req.Msg.Password) {
		return nil, connect.NewError(connect.CodeUnauthenticated, errors.New("wrong password"))
	}
	token, expires := s.Auth.Issue()
	resp := connect.NewResponse(&livev1.LoginResponse{
		Session: &livev1.Session{Operator: true, ExpiresAt: expires.Format(time.RFC3339), Name: "operator"},
	})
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

// ControlServer owns the physical stream registration.
type ControlServer struct {
	Hub     *hub.Hub
	Streams *streams.Registry
}

// OpenStream creates a stream id that the SSE handler accepts.
func (s *ControlServer) OpenStream(_ context.Context, req *connect.Request[livev1.OpenStreamRequest]) (*connect.Response[livev1.OpenStreamResponse], error) {
	id := s.Streams.Open(2 * time.Minute)
	return connect.NewResponse(&livev1.OpenStreamResponse{
		StreamId:         id,
		FromRevision:     s.Hub.LastRevision(),
		HeartbeatSeconds: 60,
	}), nil
}

// UpdateSubscriptions changes the logical scopes on an open stream.
func (s *ControlServer) UpdateSubscriptions(_ context.Context, req *connect.Request[livev1.UpdateSubscriptionsRequest]) (*connect.Response[livev1.UpdateSubscriptionsResponse], error) {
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
