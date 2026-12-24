package ratelimit

import (
	"net/http"
	"net/http/httptest"
	"testing"
	"time"
)

func newTestLimiter(now *time.Time, policy Policy) *Limiter {
	l := New(policy)
	l.now = func() time.Time { return *now }
	return l
}

func TestLimiterBlocksAfterFailuresAndReleases(t *testing.T) {
	now := time.Date(2026, 3, 20, 12, 0, 0, 0, time.UTC)
	l := newTestLimiter(&now, Policy{Failures: 3, Window: time.Minute, Block: 5 * time.Minute, MaxKeys: 10})

	for i := 0; i < 2; i++ {
		if _, blocked := l.Failure("k"); blocked {
			t.Fatalf("blocked after %d failures", i+1)
		}
		if _, blocked := l.Blocked("k"); blocked {
			t.Fatal("blocked before limit")
		}
	}

	wait, blocked := l.Failure("k")
	if !blocked || wait != 5*time.Minute {
		t.Fatalf("third failure = (%v, %v), want 5m block", wait, blocked)
	}

	now = now.Add(2 * time.Minute)
	wait, blocked = l.Blocked("k")
	if !blocked || wait != 3*time.Minute {
		t.Fatalf("remaining = (%v, %v), want 3m", wait, blocked)
	}

	now = now.Add(3 * time.Minute)
	if _, blocked := l.Blocked("k"); blocked {
		t.Fatal("still blocked after release")
	}
	if _, blocked := l.Failure("k"); blocked {
		t.Fatal("fresh failure after release blocked immediately")
	}
}

func TestLimiterForgetsOldFailures(t *testing.T) {
	now := time.Date(2026, 3, 20, 12, 0, 0, 0, time.UTC)
	l := newTestLimiter(&now, Policy{Failures: 3, Window: time.Minute, Block: time.Minute, MaxKeys: 10})

	l.Failure("k")
	l.Failure("k")
	now = now.Add(61 * time.Second)
	if _, blocked := l.Failure("k"); blocked {
		t.Fatal("old failures were not forgotten")
	}
	if _, blocked := l.Failure("k"); blocked {
		t.Fatal("blocked before the third fresh failure")
	}
	if _, blocked := l.Failure("k"); !blocked {
		t.Fatal("expected a block on the third fresh failure")
	}
}

func TestLimiterResetAndKeyBound(t *testing.T) {
	now := time.Date(2026, 3, 20, 12, 0, 0, 0, time.UTC)
	l := newTestLimiter(&now, Policy{Failures: 2, Window: time.Minute, Block: time.Minute, MaxKeys: 2})

	l.Failure("a")
	l.Reset("a")
	if _, blocked := l.Failure("a"); blocked {
		t.Fatal("reset did not clear the failure count")
	}

	l.Failure("b")
	l.Failure("c")
	l.Failure("d")
	l.mu.Lock()
	count := len(l.entries)
	l.mu.Unlock()
	if count > 2 {
		t.Fatalf("entries = %d, want at most 2", count)
	}
}

func TestClientIPMiddleware(t *testing.T) {
	var got string
	handler := Middleware(http.HandlerFunc(func(_ http.ResponseWriter, r *http.Request) {
		got = ClientIPFromContext(r.Context())
	}))
	req := httptest.NewRequest(http.MethodPost, "/", nil)
	req.RemoteAddr = "192.0.2.10:4567"
	handler.ServeHTTP(httptest.NewRecorder(), req)
	if got != "192.0.2.10" {
		t.Fatalf("ip = %q, want 192.0.2.10", got)
	}
	if ClientIPFromContext(httptest.NewRequest(http.MethodGet, "/", nil).Context()) != "unknown" {
		t.Fatal("missing ip should fall back to unknown")
	}
}
