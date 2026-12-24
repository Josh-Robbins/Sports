package api_test

import (
	"context"
	"strings"
	"testing"

	"connectrpc.com/connect"

	"github.com/covalentdesigns/ncaa-live/internal/ratelimit"

	livev1 "github.com/covalentdesigns/ncaa-live/gen/go/live/v1"
)

func TestRegisterRateLimitPerIP(t *testing.T) {
	authServer, _, _, _, _ := newAuthServers(t)
	ipA := ratelimit.WithClientIP(context.Background(), "203.0.113.10")
	ipB := ratelimit.WithClientIP(context.Background(), "203.0.113.11")

	for i := 0; i < 5; i++ {
		_, err := authServer.Register(ipA, writeRequest(&livev1.RegisterRequest{
			Name: "Fan", Email: "not-an-email", Password: "bracket-pass-123",
		}))
		if connect.CodeOf(err) != connect.CodeInvalidArgument {
			t.Fatalf("attempt %d code = %v, want invalid argument", i+1, connect.CodeOf(err))
		}
	}
	_, err := authServer.Register(ipA, writeRequest(&livev1.RegisterRequest{
		Name: "Fan", Email: "new@example.com", Password: "bracket-pass-123",
	}))
	if connect.CodeOf(err) != connect.CodeResourceExhausted {
		t.Fatalf("blocked register code = %v, want resource exhausted", connect.CodeOf(err))
	}
	if err == nil || !strings.Contains(err.Error(), "too many attempts") {
		t.Fatalf("blocked register message = %v", err)
	}
	if _, err := authServer.Register(ipB, writeRequest(&livev1.RegisterRequest{
		Name: "Fan", Email: "new@example.com", Password: "bracket-pass-123",
	})); err != nil {
		t.Fatalf("other ip register: %v", err)
	}
}

func TestSignInRateLimitByIPAndAccount(t *testing.T) {
	authServer, _, _, _, _ := newAuthServers(t)
	ipA := ratelimit.WithClientIP(context.Background(), "203.0.113.20")
	ipB := ratelimit.WithClientIP(context.Background(), "203.0.113.21")

	if _, err := authServer.Register(ipA, writeRequest(&livev1.RegisterRequest{
		Name: "Fan", Email: "fan@example.com", Password: "bracket-pass-123",
	})); err != nil {
		t.Fatalf("register fan: %v", err)
	}
	if _, err := authServer.Register(ipB, writeRequest(&livev1.RegisterRequest{
		Name: "Other", Email: "other@example.com", Password: "bracket-pass-123",
	})); err != nil {
		t.Fatalf("register other: %v", err)
	}

	for i := 0; i < 5; i++ {
		_, err := authServer.SignIn(ipA, writeRequest(&livev1.SignInRequest{
			Email: "fan@example.com", Password: "wrong-password",
		}))
		if connect.CodeOf(err) != connect.CodeUnauthenticated {
			t.Fatalf("attempt %d code = %v, want unauthenticated", i+1, connect.CodeOf(err))
		}
	}

	// The blocked IP cannot try the right password or another account.
	if _, err := authServer.SignIn(ipA, writeRequest(&livev1.SignInRequest{
		Email: "fan@example.com", Password: "bracket-pass-123",
	})); connect.CodeOf(err) != connect.CodeResourceExhausted {
		t.Fatalf("blocked ip code = %v, want resource exhausted", connect.CodeOf(err))
	}
	if _, err := authServer.SignIn(ipA, writeRequest(&livev1.SignInRequest{
		Email: "other@example.com", Password: "bracket-pass-123",
	})); connect.CodeOf(err) != connect.CodeResourceExhausted {
		t.Fatalf("blocked ip other account code = %v, want resource exhausted", connect.CodeOf(err))
	}

	// The account key also slows attempts from another IP on the same account.
	if _, err := authServer.SignIn(ipB, writeRequest(&livev1.SignInRequest{
		Email: "fan@example.com", Password: "bracket-pass-123",
	})); connect.CodeOf(err) != connect.CodeResourceExhausted {
		t.Fatalf("blocked account code = %v, want resource exhausted", connect.CodeOf(err))
	}

	// A different account from a different IP still works.
	if _, err := authServer.SignIn(ipB, writeRequest(&livev1.SignInRequest{
		Email: "other@example.com", Password: "bracket-pass-123",
	})); err != nil {
		t.Fatalf("unblocked sign in: %v", err)
	}
}

func TestOperatorLoginRateLimit(t *testing.T) {
	authServer, _, _, _, _ := newAuthServers(t)
	ipA := ratelimit.WithClientIP(context.Background(), "203.0.113.30")
	ipB := ratelimit.WithClientIP(context.Background(), "203.0.113.31")

	for i := 0; i < 5; i++ {
		_, err := authServer.Login(ipA, writeRequest(&livev1.LoginRequest{Password: "nope"}))
		if connect.CodeOf(err) != connect.CodeUnauthenticated {
			t.Fatalf("attempt %d code = %v, want unauthenticated", i+1, connect.CodeOf(err))
		}
	}
	if _, err := authServer.Login(ipA, writeRequest(&livev1.LoginRequest{Password: "operator-secret"})); connect.CodeOf(err) != connect.CodeResourceExhausted {
		t.Fatalf("blocked operator code = %v, want resource exhausted", connect.CodeOf(err))
	}
	if _, err := authServer.Login(ipB, writeRequest(&livev1.LoginRequest{Password: "operator-secret"})); err != nil {
		t.Fatalf("other ip operator login: %v", err)
	}
}

func TestSuccessfulSignInClearsFailures(t *testing.T) {
	authServer, _, _, _, _ := newAuthServers(t)
	ip := ratelimit.WithClientIP(context.Background(), "203.0.113.40")
	if _, err := authServer.Register(ip, writeRequest(&livev1.RegisterRequest{
		Name: "Fan", Email: "fan@example.com", Password: "bracket-pass-123",
	})); err != nil {
		t.Fatalf("register: %v", err)
	}

	for round := 0; round < 2; round++ {
		for i := 0; i < 4; i++ {
			_, err := authServer.SignIn(ip, writeRequest(&livev1.SignInRequest{
				Email: "fan@example.com", Password: "wrong-password",
			}))
			if connect.CodeOf(err) != connect.CodeUnauthenticated {
				t.Fatalf("round %d attempt %d code = %v", round, i+1, connect.CodeOf(err))
			}
		}
		if _, err := authServer.SignIn(ip, writeRequest(&livev1.SignInRequest{
			Email: "fan@example.com", Password: "bracket-pass-123",
		})); err != nil {
			t.Fatalf("round %d sign in: %v", round, err)
		}
	}
}
