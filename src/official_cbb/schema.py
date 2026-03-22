SCHEMA_SQL = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS source_registry (
    id INTEGER PRIMARY KEY,
    slug TEXT NOT NULL UNIQUE,
    authority_level TEXT NOT NULL CHECK (
        authority_level IN ('ncaa', 'school', 'conference', 'media')
    ),
    name TEXT NOT NULL,
    base_url TEXT,
    allowed_hosts_json TEXT NOT NULL DEFAULT '[]',
    notes TEXT,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS teams (
    id INTEGER PRIMARY KEY,
    ncaa_team_id TEXT UNIQUE,
    school_slug TEXT UNIQUE,
    display_name TEXT NOT NULL,
    short_name TEXT,
    conference TEXT,
    division TEXT NOT NULL DEFAULT 'D1',
    official_site_url TEXT,
    ncaa_stats_url TEXT,
    active INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0, 1)),
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS players (
    id INTEGER PRIMARY KEY,
    ncaa_player_id TEXT UNIQUE,
    full_name TEXT NOT NULL,
    first_name TEXT,
    last_name TEXT,
    position TEXT,
    class_year TEXT,
    height_inches INTEGER,
    weight_lbs INTEGER,
    hometown TEXT,
    official_profile_url TEXT,
    active INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0, 1)),
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS document_snapshots (
    id INTEGER PRIMARY KEY,
    source_id INTEGER NOT NULL REFERENCES source_registry(id),
    team_id INTEGER REFERENCES teams(id),
    season INTEGER,
    conference_code TEXT,
    url TEXT NOT NULL,
    title TEXT,
    published_at TEXT,
    fetched_at TEXT NOT NULL,
    content_type TEXT,
    checksum_sha256 TEXT NOT NULL,
    storage_path TEXT NOT NULL UNIQUE,
    parser_hint TEXT,
    is_official INTEGER NOT NULL DEFAULT 1 CHECK (is_official IN (0, 1)),
    UNIQUE (source_id, url, checksum_sha256)
);

CREATE INDEX IF NOT EXISTS idx_document_snapshots_source_id
    ON document_snapshots (source_id);

CREATE INDEX IF NOT EXISTS idx_document_snapshots_team_id
    ON document_snapshots (team_id);

CREATE TABLE IF NOT EXISTS team_seasons (
    id INTEGER PRIMARY KEY,
    team_id INTEGER NOT NULL REFERENCES teams(id),
    season INTEGER NOT NULL,
    conference TEXT,
    head_coach TEXT,
    roster_url TEXT,
    official_notes_url TEXT,
    ncaa_stats_url TEXT,
    UNIQUE (team_id, season)
);

CREATE TABLE IF NOT EXISTS roster_memberships (
    id INTEGER PRIMARY KEY,
    team_season_id INTEGER NOT NULL REFERENCES team_seasons(id) ON DELETE CASCADE,
    player_id INTEGER NOT NULL REFERENCES players(id),
    jersey_number TEXT,
    position TEXT,
    role TEXT,
    active_on_roster INTEGER NOT NULL DEFAULT 1 CHECK (active_on_roster IN (0, 1)),
    started_on TEXT,
    ended_on TEXT,
    source_document_id INTEGER REFERENCES document_snapshots(id),
    UNIQUE (team_season_id, player_id)
);

CREATE TABLE IF NOT EXISTS games (
    id INTEGER PRIMARY KEY,
    ncaa_game_id TEXT UNIQUE,
    season INTEGER NOT NULL,
    scheduled_at TEXT,
    status TEXT NOT NULL DEFAULT 'scheduled'
        CHECK (status IN ('scheduled', 'live', 'final', 'postponed', 'cancelled')),
    round TEXT,
    bracket_region TEXT,
    venue TEXT,
    city TEXT,
    state TEXT,
    neutral_site INTEGER NOT NULL DEFAULT 0 CHECK (neutral_site IN (0, 1)),
    home_team_id INTEGER REFERENCES teams(id),
    away_team_id INTEGER REFERENCES teams(id),
    winning_team_id INTEGER REFERENCES teams(id),
    source_document_id INTEGER REFERENCES document_snapshots(id)
);

CREATE TABLE IF NOT EXISTS team_game_stats (
    id INTEGER PRIMARY KEY,
    game_id INTEGER NOT NULL REFERENCES games(id) ON DELETE CASCADE,
    team_id INTEGER NOT NULL REFERENCES teams(id),
    is_home INTEGER NOT NULL DEFAULT 0 CHECK (is_home IN (0, 1)),
    is_winner INTEGER CHECK (is_winner IN (0, 1)),
    points INTEGER,
    possessions REAL,
    pace REAL,
    efg_pct REAL,
    turnover_pct REAL,
    offensive_rebound_pct REAL,
    free_throw_rate REAL,
    two_point_pct REAL,
    three_point_pct REAL,
    three_point_attempt_rate REAL,
    assist_rate REAL,
    steal_rate REAL,
    block_rate REAL,
    foul_rate REAL,
    extras_json TEXT NOT NULL DEFAULT '{}',
    UNIQUE (game_id, team_id)
);

CREATE TABLE IF NOT EXISTS player_game_stats (
    id INTEGER PRIMARY KEY,
    game_id INTEGER NOT NULL REFERENCES games(id) ON DELETE CASCADE,
    team_id INTEGER NOT NULL REFERENCES teams(id),
    player_id INTEGER NOT NULL REFERENCES players(id),
    started INTEGER NOT NULL DEFAULT 0 CHECK (started IN (0, 1)),
    availability_status TEXT,
    minutes TEXT,
    points INTEGER,
    rebounds INTEGER,
    assists INTEGER,
    steals INTEGER,
    blocks INTEGER,
    turnovers INTEGER,
    fouls INTEGER,
    fg_made INTEGER,
    fg_attempts INTEGER,
    three_pt_made INTEGER,
    three_pt_attempts INTEGER,
    ft_made INTEGER,
    ft_attempts INTEGER,
    extras_json TEXT NOT NULL DEFAULT '{}',
    UNIQUE (game_id, player_id)
);

CREATE TABLE IF NOT EXISTS availability_reports (
    id INTEGER PRIMARY KEY,
    player_id INTEGER NOT NULL REFERENCES players(id),
    team_id INTEGER NOT NULL REFERENCES teams(id),
    game_id INTEGER REFERENCES games(id),
    report_date TEXT NOT NULL,
    status TEXT NOT NULL CHECK (
        status IN ('available', 'out', 'suspended', 'ineligible', 'limited', 'unknown')
    ),
    detail TEXT,
    expected_minutes INTEGER,
    confidence REAL NOT NULL DEFAULT 1.0 CHECK (confidence >= 0.0 AND confidence <= 1.0),
    source_document_id INTEGER REFERENCES document_snapshots(id),
    is_official INTEGER NOT NULL DEFAULT 1 CHECK (is_official IN (0, 1)),
    UNIQUE (player_id, team_id, game_id, report_date, status, source_document_id)
);

CREATE TABLE IF NOT EXISTS derived_feature_snapshots (
    id INTEGER PRIMARY KEY,
    entity_type TEXT NOT NULL CHECK (entity_type IN ('team', 'player', 'game')),
    entity_id INTEGER NOT NULL,
    season INTEGER NOT NULL,
    as_of_date TEXT NOT NULL,
    feature_set TEXT NOT NULL,
    values_json TEXT NOT NULL,
    source_basis_json TEXT NOT NULL DEFAULT '[]',
    UNIQUE (entity_type, entity_id, season, as_of_date, feature_set)
);

CREATE TABLE IF NOT EXISTS tournaments (
    id INTEGER PRIMARY KEY,
    slug TEXT NOT NULL UNIQUE,
    season INTEGER NOT NULL,
    ncaa_season_year INTEGER,
    title TEXT NOT NULL,
    division TEXT NOT NULL DEFAULT 'D1',
    gender TEXT NOT NULL DEFAULT 'men',
    official_bracket_url TEXT,
    team_stats_url TEXT,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (season, division, gender)
);

CREATE TABLE IF NOT EXISTS tournament_rounds (
    id INTEGER PRIMARY KEY,
    tournament_id INTEGER NOT NULL REFERENCES tournaments(id) ON DELETE CASCADE,
    round_number INTEGER NOT NULL,
    title TEXT NOT NULL,
    subtitle TEXT,
    label TEXT,
    UNIQUE (tournament_id, round_number)
);

CREATE TABLE IF NOT EXISTS tournament_regions (
    id INTEGER PRIMARY KEY,
    tournament_id INTEGER NOT NULL REFERENCES tournaments(id) ON DELETE CASCADE,
    section_id INTEGER,
    position TEXT NOT NULL,
    title TEXT,
    abbreviation TEXT,
    UNIQUE (tournament_id, position)
);

CREATE INDEX IF NOT EXISTS idx_tournament_regions_tournament_id
    ON tournament_regions (tournament_id);

CREATE TABLE IF NOT EXISTS tournament_games (
    id INTEGER PRIMARY KEY,
    tournament_id INTEGER NOT NULL REFERENCES tournaments(id) ON DELETE CASCADE,
    round_id INTEGER NOT NULL REFERENCES tournament_rounds(id),
    region_id INTEGER REFERENCES tournament_regions(id),
    bracket_id INTEGER NOT NULL,
    contest_id INTEGER,
    championship_id INTEGER,
    start_date TEXT,
    start_time_epoch INTEGER,
    has_start_time INTEGER NOT NULL DEFAULT 0 CHECK (has_start_time IN (0, 1)),
    game_state TEXT,
    game_state_code INTEGER,
    gamestate_display TEXT,
    status_code_display TEXT,
    current_period TEXT,
    contest_clock TEXT,
    period INTEGER,
    victor_game_position TEXT,
    victor_bracket_id INTEGER,
    broadcaster_id TEXT,
    broadcaster_name TEXT,
    venue_id TEXT,
    venue_name TEXT,
    winner_of_json TEXT NOT NULL DEFAULT '[]',
    source_document_id INTEGER REFERENCES document_snapshots(id),
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (tournament_id, bracket_id)
);

CREATE INDEX IF NOT EXISTS idx_tournament_games_tournament_id
    ON tournament_games (tournament_id);

CREATE INDEX IF NOT EXISTS idx_tournament_games_round_id
    ON tournament_games (round_id);

CREATE TABLE IF NOT EXISTS tournament_game_teams (
    id INTEGER PRIMARY KEY,
    tournament_game_id INTEGER NOT NULL REFERENCES tournament_games(id) ON DELETE CASCADE,
    slot_number INTEGER NOT NULL CHECK (slot_number IN (1, 2)),
    team_id INTEGER REFERENCES teams(id),
    ncaa_team_id TEXT,
    display_name TEXT,
    short_name TEXT,
    seo_name TEXT,
    nickname TEXT,
    seed INTEGER,
    color TEXT,
    wins INTEGER,
    losses INTEGER,
    score INTEGER,
    is_top INTEGER NOT NULL DEFAULT 0 CHECK (is_top IN (0, 1)),
    is_home INTEGER NOT NULL DEFAULT 0 CHECK (is_home IN (0, 1)),
    is_winner INTEGER NOT NULL DEFAULT 0 CHECK (is_winner IN (0, 1)),
    UNIQUE (tournament_game_id, slot_number)
);

CREATE INDEX IF NOT EXISTS idx_tournament_game_teams_game_id
    ON tournament_game_teams (tournament_game_id);

CREATE TABLE IF NOT EXISTS team_stat_snapshots (
    id INTEGER PRIMARY KEY,
    tournament_id INTEGER NOT NULL REFERENCES tournaments(id) ON DELETE CASCADE,
    team_id INTEGER NOT NULL REFERENCES teams(id),
    season INTEGER NOT NULL,
    as_of_date TEXT NOT NULL,
    source_document_id INTEGER REFERENCES document_snapshots(id),
    metric_set TEXT NOT NULL DEFAULT 'ncaa_tournament_team_stats',
    seed INTEGER,
    market TEXT,
    netranking INTEGER,
    awp REAL,
    sos REAL,
    values_json TEXT NOT NULL,
    UNIQUE (tournament_id, team_id, season, as_of_date, metric_set)
);

CREATE INDEX IF NOT EXISTS idx_team_stat_snapshots_tournament_id
    ON team_stat_snapshots (tournament_id);

CREATE TABLE IF NOT EXISTS bracket_prediction_runs (
    id INTEGER PRIMARY KEY,
    tournament_id INTEGER NOT NULL REFERENCES tournaments(id) ON DELETE CASCADE,
    season INTEGER NOT NULL,
    simulations INTEGER NOT NULL,
    model_version TEXT NOT NULL,
    calibration_summary_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_bracket_prediction_runs_tournament_id
    ON bracket_prediction_runs (tournament_id, created_at);

CREATE TABLE IF NOT EXISTS bracket_prediction_matchups (
    id INTEGER PRIMARY KEY,
    run_id INTEGER NOT NULL REFERENCES bracket_prediction_runs(id) ON DELETE CASCADE,
    tournament_game_id INTEGER NOT NULL,
    bracket_id INTEGER NOT NULL,
    round_number INTEGER NOT NULL,
    round_label TEXT NOT NULL,
    region TEXT NOT NULL,
    team_a_team_id INTEGER REFERENCES teams(id),
    team_a_name TEXT NOT NULL,
    team_a_seed INTEGER NOT NULL,
    team_b_team_id INTEGER REFERENCES teams(id),
    team_b_name TEXT NOT NULL,
    team_b_seed INTEGER NOT NULL,
    predicted_winner_team_id INTEGER REFERENCES teams(id),
    predicted_winner_name TEXT NOT NULL,
    predicted_winner_seed INTEGER NOT NULL,
    favorite_team_id INTEGER REFERENCES teams(id),
    favorite_team_name TEXT NOT NULL,
    favorite_win_probability REAL NOT NULL,
    simulated_win_pct REAL NOT NULL,
    seed_gap_bucket TEXT NOT NULL,
    state_status TEXT NOT NULL,
    state_label TEXT NOT NULL,
    state_is_official INTEGER NOT NULL DEFAULT 0 CHECK (state_is_official IN (0, 1)),
    explanation_summary TEXT,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (run_id, tournament_game_id)
);

CREATE INDEX IF NOT EXISTS idx_bracket_prediction_matchups_game_id
    ON bracket_prediction_matchups (tournament_game_id, run_id);

CREATE INDEX IF NOT EXISTS idx_bracket_prediction_matchups_state
    ON bracket_prediction_matchups (state_is_official, bracket_id);

CREATE TABLE IF NOT EXISTS bracket_prediction_evaluations (
    id INTEGER PRIMARY KEY,
    prediction_matchup_id INTEGER NOT NULL UNIQUE
        REFERENCES bracket_prediction_matchups(id) ON DELETE CASCADE,
    tournament_game_id INTEGER NOT NULL,
    season INTEGER NOT NULL,
    bracket_id INTEGER NOT NULL,
    round_number INTEGER NOT NULL,
    round_label TEXT NOT NULL,
    seed_gap_bucket TEXT NOT NULL,
    official_winner_team_id INTEGER REFERENCES teams(id),
    official_winner_name TEXT NOT NULL,
    predicted_winner_team_id INTEGER REFERENCES teams(id),
    predicted_winner_name TEXT NOT NULL,
    predicted_winner_correct INTEGER NOT NULL CHECK (predicted_winner_correct IN (0, 1)),
    favorite_team_id INTEGER REFERENCES teams(id),
    favorite_team_name TEXT NOT NULL,
    favorite_win_probability REAL NOT NULL,
    favorite_outcome REAL NOT NULL,
    favorite_won INTEGER NOT NULL CHECK (favorite_won IN (0, 1)),
    brier_score REAL NOT NULL,
    log_loss REAL NOT NULL,
    evaluated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_bracket_prediction_evaluations_season
    ON bracket_prediction_evaluations (season, round_number);

CREATE TABLE IF NOT EXISTS source_watches (
    id INTEGER PRIMARY KEY,
    source_id INTEGER NOT NULL REFERENCES source_registry(id),
    team_id INTEGER REFERENCES teams(id),
    season INTEGER,
    conference_code TEXT,
    label TEXT NOT NULL,
    url TEXT NOT NULL,
    watch_type TEXT NOT NULL DEFAULT 'document',
    parser_hint TEXT,
    poll_interval_minutes INTEGER NOT NULL DEFAULT 60
        CHECK (poll_interval_minutes >= 5 AND poll_interval_minutes <= 10080),
    active INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0, 1)),
    last_snapshot_id INTEGER REFERENCES document_snapshots(id),
    last_checked_at TEXT,
    last_changed_at TEXT,
    last_status_code INTEGER,
    last_error TEXT,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (source_id, url)
);

CREATE INDEX IF NOT EXISTS idx_source_watches_active
    ON source_watches (active, last_checked_at);

CREATE TABLE IF NOT EXISTS source_watch_runs (
    id INTEGER PRIMARY KEY,
    watch_id INTEGER NOT NULL REFERENCES source_watches(id) ON DELETE CASCADE,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    outcome TEXT NOT NULL CHECK (outcome IN ('updated', 'unchanged', 'error')),
    status_code INTEGER,
    snapshot_id INTEGER REFERENCES document_snapshots(id),
    checksum_sha256 TEXT,
    error_text TEXT
);

CREATE INDEX IF NOT EXISTS idx_source_watch_runs_watch_id
    ON source_watch_runs (watch_id, started_at);

CREATE TABLE IF NOT EXISTS data_checkpoints (
    id INTEGER PRIMARY KEY,
    label TEXT NOT NULL,
    note TEXT,
    active_watch_count INTEGER NOT NULL DEFAULT 0,
    captured_watch_count INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS data_checkpoint_entries (
    id INTEGER PRIMARY KEY,
    checkpoint_id INTEGER NOT NULL REFERENCES data_checkpoints(id) ON DELETE CASCADE,
    watch_id INTEGER NOT NULL REFERENCES source_watches(id) ON DELETE CASCADE,
    snapshot_id INTEGER REFERENCES document_snapshots(id),
    status_code INTEGER,
    error_text TEXT,
    captured_at TEXT NOT NULL,
    UNIQUE (checkpoint_id, watch_id)
);

CREATE INDEX IF NOT EXISTS idx_data_checkpoint_entries_checkpoint_id
    ON data_checkpoint_entries (checkpoint_id, watch_id);
"""
