package api

import (
	"context"
	"fmt"
	"math"
	"time"

	"connectrpc.com/connect"

	"github.com/covalentdesigns/ncaa-live/internal/ratelimit"
)

const (
	signInIPKeyPrefix      = "signin-ip:"
	signInUserKeyPrefix    = "signin-user:"
	registerIPKeyPrefix    = "register-ip:"
	operatorLoginKeyPrefix = "operator-login:"
)

func registerLimitKey(ctx context.Context) string {
	return registerIPKeyPrefix + ratelimit.ClientIPFromContext(ctx)
}

func signInIPLimitKey(ctx context.Context) string {
	return signInIPKeyPrefix + ratelimit.ClientIPFromContext(ctx)
}

func signInUserLimitKey(email string) string {
	return signInUserKeyPrefix + email
}

func operatorLimitKey(ctx context.Context) string {
	return operatorLoginKeyPrefix + ratelimit.ClientIPFromContext(ctx)
}

func (s *AuthServer) requireNotBlocked(keys ...string) error {
	if s.Limiter == nil {
		return nil
	}
	var longest time.Duration
	blocked := false
	for _, key := range keys {
		if key == "" {
			continue
		}
		if wait, ok := s.Limiter.Blocked(key); ok && (!blocked || wait > longest) {
			longest = wait
			blocked = true
		}
	}
	if blocked {
		return tooManyAttemptsError(longest)
	}
	return nil
}

func (s *AuthServer) recordFailure(keys ...string) {
	if s.Limiter == nil {
		return
	}
	for _, key := range keys {
		if key != "" {
			s.Limiter.Failure(key)
		}
	}
}

func (s *AuthServer) resetFailures(keys ...string) {
	if s.Limiter == nil {
		return
	}
	for _, key := range keys {
		if key != "" {
			s.Limiter.Reset(key)
		}
	}
}

func tooManyAttemptsError(wait time.Duration) error {
	seconds := int(math.Ceil(wait.Seconds()))
	if seconds < 1 {
		seconds = 1
	}
	if seconds >= 60 {
		minutes := (seconds + 59) / 60
		return connect.NewError(connect.CodeResourceExhausted, fmt.Errorf("too many attempts; try again in %d minute%s", minutes, plural(minutes)))
	}
	return connect.NewError(connect.CodeResourceExhausted, fmt.Errorf("too many attempts; try again in %d second%s", seconds, plural(seconds)))
}

func plural(n int) string {
	if n == 1 {
		return ""
	}
	return "s"
}
