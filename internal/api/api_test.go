package api_test

import (
	"context"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"path/filepath"
	"testing"

	"connectrpc.com/connect"

	"github.com/covalentdesigns/ncaa-live/internal/api"
	"github.com/covalentdesigns/ncaa-live/internal/auth"
	"github.com/covalentdesigns/ncaa-live/internal/db"
	"github.com/covalentdesigns/ncaa-live/internal/ent"
	"github.com/covalentdesigns/ncaa-live/internal/jobs"

	livev1 "github.com/covalentdesigns/ncaa-live/gen/go/live/v1"
)

func newOpsServer(t *testing.T) (*api.OpsServer, *ent.Client) {
	t.Helper()
	ctx := context.Background()
	dsn := "file:" + filepath.Join(t.TempDir(), "api-test.db") + "?_fk=1"
	client, sqlDB, err := db.Open(ctx, dsn)
	if err != nil {
		t.Fatalf("open database: %v", err)
	}
	t.Cleanup(func() {
		_ = sqlDB.Close()
		_ = client.Close()
	})
	return &api.OpsServer{Jobs: &jobs.Enqueuer{Client: client, DB: sqlDB}}, client
}

// operatorContext runs a request with a valid session cookie through the auth
// middleware, so the API sees a real operator context.
func operatorContext(t *testing.T, manager *auth.Manager) context.Context {
	t.Helper()
	token, expires := manager.Issue()
	req := httptest.NewRequest(http.MethodPost, "/", nil)
	req.AddCookie(manager.Cookie(token, expires))

	var ctx context.Context
	handler := manager.Middleware(http.HandlerFunc(func(_ http.ResponseWriter, r *http.Request) {
		ctx = r.Context()
	}))
	handler.ServeHTTP(httptest.NewRecorder(), req)
	if !auth.IsOperator(ctx) {
		t.Fatal("operator context was not set")
	}
	return ctx
}

func TestTriggerIngestQueuesTheNamedSource(t *testing.T) {
	server, client := newOpsServer(t)
	ctx := operatorContext(t, auth.New("test-key", "secret", false))

	for _, source := range []string{"ncaa-bracket", "ncaa-stats", "espn-news", "all"} {
		req := connect.NewRequest(&livev1.TriggerIngestRequest{Source: source, Full: true})
		req.Header().Set(auth.HeaderName, "1")
		resp, err := server.TriggerIngest(ctx, req)
		if err != nil {
			t.Fatalf("trigger %s: %v", source, err)
		}
		if resp.Msg.Job == nil || resp.Msg.Job.Kind != "ingest" {
			t.Fatalf("trigger %s: unexpected job %+v", source, resp.Msg.Job)
		}

		row, err := client.Job.Get(context.Background(), int(resp.Msg.Job.Id))
		if err != nil {
			t.Fatalf("load job: %v", err)
		}
		var payload struct {
			Source string `json:"source"`
			Full   bool   `json:"full"`
		}
		if err := json.Unmarshal([]byte(row.PayloadJSON), &payload); err != nil {
			t.Fatalf("decode payload: %v", err)
		}
		if payload.Source != source || !payload.Full {
			t.Fatalf("payload = %+v, want source %q and full true", payload, source)
		}
	}
}

func TestTriggerIngestRejectsUnknownSource(t *testing.T) {
	server, _ := newOpsServer(t)
	ctx := operatorContext(t, auth.New("test-key", "secret", false))

	for _, source := range []string{"", "nope"} {
		req := connect.NewRequest(&livev1.TriggerIngestRequest{Source: source})
		req.Header().Set(auth.HeaderName, "1")
		_, err := server.TriggerIngest(ctx, req)
		if connect.CodeOf(err) != connect.CodeInvalidArgument {
			t.Fatalf("source %q: code = %v, want invalid argument", source, connect.CodeOf(err))
		}
	}
}

func TestTriggerIngestRequiresOperatorAndHeader(t *testing.T) {
	server, _ := newOpsServer(t)
	manager := auth.New("test-key", "secret", false)

	req := connect.NewRequest(&livev1.TriggerIngestRequest{Source: "all"})
	req.Header().Set(auth.HeaderName, "1")
	if _, err := server.TriggerIngest(context.Background(), req); connect.CodeOf(err) != connect.CodePermissionDenied {
		t.Fatalf("anonymous: code = %v, want permission denied", connect.CodeOf(err))
	}

	ctx := operatorContext(t, manager)
	req = connect.NewRequest(&livev1.TriggerIngestRequest{Source: "all"})
	if _, err := server.TriggerIngest(ctx, req); connect.CodeOf(err) != connect.CodePermissionDenied {
		t.Fatalf("no header: code = %v, want permission denied", connect.CodeOf(err))
	}
}
