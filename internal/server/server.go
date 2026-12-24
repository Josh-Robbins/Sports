package server

import (
	"context"
	"log/slog"
	"net/http"
	"os"
	"path/filepath"
	"strings"
	"time"

	"github.com/go-chi/chi/v5"
	"github.com/go-chi/chi/v5/middleware"

	"github.com/covalentdesigns/ncaa-live/internal/api"
	"github.com/covalentdesigns/ncaa-live/internal/auth"
	"github.com/covalentdesigns/ncaa-live/internal/ratelimit"
	"github.com/covalentdesigns/ncaa-live/internal/sse"

	livev1connect "github.com/covalentdesigns/ncaa-live/gen/go/live/v1/livev1connect"
)

// New builds the HTTP router.
func New(
	board *api.BoardServer,
	ops *api.OpsServer,
	authServer *api.AuthServer,
	control *api.ControlServer,
	sessions *auth.Manager,
	stream *sse.Handler,
	staticDir string,
	log *slog.Logger,
) http.Handler {
	r := chi.NewRouter()

	r.Use(middleware.RequestID)
	r.Use(middleware.RealIP)
	r.Use(ratelimit.Middleware)
	r.Use(middleware.Recoverer)
	r.Use(requestLogger(log))
	r.Use(securityHeaders)
	r.Use(sessions.Middleware)

	r.Get("/healthz", func(w http.ResponseWriter, _ *http.Request) {
		w.Header().Set("Content-Type", "application/json")
		_, _ = w.Write([]byte(`{"status":"ok"}`))
	})
	r.Get("/readyz", func(w http.ResponseWriter, r *http.Request) {
		ctx, cancel := context.WithTimeout(r.Context(), 2*time.Second)
		defer cancel()
		if err := board.Store.DB.PingContext(ctx); err != nil {
			http.Error(w, "database unavailable", http.StatusServiceUnavailable)
			return
		}
		if _, err := os.Stat(filepath.Join(staticDir, "index.html")); err != nil {
			http.Error(w, "frontend unavailable", http.StatusServiceUnavailable)
			return
		}
		w.Header().Set("Content-Type", "application/json")
		_, _ = w.Write([]byte(`{"status":"ready"}`))
	})

	boardPath, boardHandler := livev1connect.NewBoardServiceHandler(board)
	opsPath, opsHandler := livev1connect.NewOpsServiceHandler(ops)
	authPath, authHandler := livev1connect.NewAuthServiceHandler(authServer)
	controlPath, controlHandler := livev1connect.NewControlServiceHandler(control)

	r.Mount(boardPath, boardHandler)
	r.Mount(opsPath, opsHandler)
	r.Mount(authPath, authHandler)
	r.Mount(controlPath, controlHandler)

	r.Get("/live", stream.ServeHTTP)

	r.NotFound(spaHandler(staticDir))
	r.Get("/*", spaHandler(staticDir))

	return r
}

func requestLogger(log *slog.Logger) func(http.Handler) http.Handler {
	return func(next http.Handler) http.Handler {
		return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
			start := time.Now()
			ww := middleware.NewWrapResponseWriter(w, r.ProtoMajor)
			next.ServeHTTP(ww, r)
			if strings.HasPrefix(r.URL.Path, "/healthz") {
				return
			}
			log.Info("http",
				"method", r.Method,
				"path", r.URL.Path,
				"status", ww.Status(),
				"duration_ms", time.Since(start).Milliseconds(),
			)
		})
	}
}

func securityHeaders(next http.Handler) http.Handler {
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("X-Content-Type-Options", "nosniff")
		w.Header().Set("X-Frame-Options", "DENY")
		w.Header().Set("Referrer-Policy", "no-referrer")
		w.Header().Set("Permissions-Policy", "geolocation=(), microphone=(), camera=()")
		if strings.HasPrefix(r.URL.Path, "/rpc") || strings.HasPrefix(r.URL.Path, "/live") || strings.HasPrefix(r.URL.Path, "/healthz") || r.URL.Path == "/readyz" {
			w.Header().Set("Cache-Control", "no-store")
		}
		w.Header().Set("Content-Security-Policy",
			"default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "+
				"img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'self'; object-src 'none'")
		next.ServeHTTP(w, r)
	})
}

func spaHandler(staticDir string) http.HandlerFunc {
	return func(w http.ResponseWriter, r *http.Request) {
		if strings.HasPrefix(r.URL.Path, "/rpc") || strings.HasPrefix(r.URL.Path, "/live") {
			http.NotFound(w, r)
			return
		}

		clean := filepath.Clean(strings.TrimPrefix(r.URL.Path, "/"))
		if clean != "." && !strings.HasPrefix(clean, "..") {
			candidate := filepath.Join(staticDir, clean)
			if info, err := os.Stat(candidate); err == nil && !info.IsDir() {
				if strings.HasPrefix(r.URL.Path, "/assets/") {
					w.Header().Set("Cache-Control", "public, max-age=31536000, immutable")
				} else {
					w.Header().Set("Cache-Control", "no-cache")
				}
				http.ServeFile(w, r, candidate)
				return
			}
		}
		if strings.HasPrefix(r.URL.Path, "/assets/") {
			http.NotFound(w, r)
			return
		}

		index := filepath.Join(staticDir, "index.html")
		if _, err := os.Stat(index); err != nil {
			http.Error(w, "frontend is not built yet", http.StatusServiceUnavailable)
			return
		}
		w.Header().Set("Cache-Control", "no-cache")
		http.ServeFile(w, r, index)
	}
}
