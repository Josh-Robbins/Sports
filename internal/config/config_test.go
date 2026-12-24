package config

import (
	"strings"
	"testing"
)

func TestProductionConfiguration(t *testing.T) {
	for _, tc := range []struct {
		name, dsn, key, password string
		valid                    bool
	}{
		{"postgres", "postgres://localhost/live", strings.Repeat("a", 64), "operator", true},
		{"postgresql", "postgresql://localhost/live", strings.Repeat("a", 32), "operator", true},
		{"missing key", "postgres://localhost/live", "", "operator", false},
		{"short key", "postgres://localhost/live", "short", "operator", false},
		{"missing password", "postgres://localhost/live", strings.Repeat("a", 64), "", false},
		{"sqlite", "file:live.db", strings.Repeat("a", 64), "operator", false},
		{"bare path", "live.db", strings.Repeat("a", 64), "operator", false},
	} {
		t.Run(tc.name, func(t *testing.T) {
			t.Setenv("LIVE_ENV", "production")
			t.Setenv("LIVE_DATABASE_URL", tc.dsn)
			t.Setenv("LIVE_SESSION_KEY", tc.key)
			t.Setenv("LIVE_OPERATOR_PASSWORD", tc.password)
			t.Setenv("LIVE_SEASON", "2026")
			_, err := Load()
			if (err == nil) != tc.valid {
				t.Fatalf("valid = %v, error = %v", tc.valid, err)
			}
		})
	}
}
