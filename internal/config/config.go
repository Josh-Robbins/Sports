package config

import (
	"fmt"
	"os"
	"strconv"
	"strings"
)

// Config is the resolved process configuration.
type Config struct {
	Addr             string
	DatabaseURL      string
	SessionKey       string
	OperatorPassword string
	StaticDir        string
	Env              string
	Season           int
}

// Load reads configuration from the environment and applies safe defaults.
func Load() (Config, error) {
	cfg := Config{
		Addr:             env("LIVE_ADDR", "127.0.0.1:8080"),
		DatabaseURL:      env("LIVE_DATABASE_URL", "file:./data/live.db?_pragma=busy_timeout(5000)&_pragma=journal_mode(WAL)&_pragma=foreign_keys(1)"),
		SessionKey:       os.Getenv("LIVE_SESSION_KEY"),
		OperatorPassword: os.Getenv("LIVE_OPERATOR_PASSWORD"),
		StaticDir:        env("LIVE_STATIC_DIR", "./frontend/dist"),
		Env:              env("LIVE_ENV", "development"),
	}

	if raw := os.Getenv("LIVE_SEASON"); raw != "" {
		season, err := strconv.Atoi(raw)
		if err != nil {
			return Config{}, fmt.Errorf("LIVE_SEASON must be a number: %w", err)
		}
		cfg.Season = season
	}

	if cfg.SessionKey == "" {
		if cfg.Env == "production" {
			return Config{}, fmt.Errorf("LIVE_SESSION_KEY is required in production")
		}
		// A fixed development key keeps sessions valid across restarts.
		cfg.SessionKey = "dev-only-session-key-change-me"
	}

	if cfg.IsProduction() && len(cfg.SessionKey) < 32 {
		return Config{}, fmt.Errorf("LIVE_SESSION_KEY must contain at least 32 bytes in production")
	}
	if cfg.IsProduction() && strings.TrimSpace(cfg.OperatorPassword) == "" {
		return Config{}, fmt.Errorf("LIVE_OPERATOR_PASSWORD is required in production")
	}
	if cfg.IsProduction() && !cfg.IsPostgres() {
		return Config{}, fmt.Errorf("production needs LIVE_DATABASE_URL with a postgres:// URL")
	}

	return cfg, nil
}

// IsPostgres reports whether the DSN selects the Postgres profile.
func (c Config) IsPostgres() bool {
	return strings.HasPrefix(c.DatabaseURL, "postgres://") || strings.HasPrefix(c.DatabaseURL, "postgresql://")
}

// IsProduction reports whether the deployment is production.
func (c Config) IsProduction() bool {
	return c.Env == "production"
}

func env(name, fallback string) string {
	if value := strings.TrimSpace(os.Getenv(name)); value != "" {
		return value
	}
	return fallback
}
