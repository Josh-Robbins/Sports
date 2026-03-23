from __future__ import annotations

from pydantic import BaseModel, Field


class HealthResponse(BaseModel):
    status: str
    app_env: str
    db_path: str
    snapshots_dir: str
    source_count: int
    snapshot_count: int
    team_count: int
    tournament_count: int = 0
    watch_count: int = 0


class ClientStateResponse(BaseModel):
    checked_at: str
    season: int | None = None
    board_revision: str | None = None
    backend_loaded_revision: str
    backend_source_revision: str
    frontend_revision: str | None = None
    restart_required: bool


class SourceResponse(BaseModel):
    id: int
    slug: str
    authority_level: str
    name: str
    base_url: str | None = None
    allowed_hosts: list[str]
    notes: str | None = None


class SnapshotResponse(BaseModel):
    id: int
    source_slug: str
    team_id: int | None = None
    season: int | None = None
    conference_code: str | None = None
    url: str
    title: str | None = None
    published_at: str | None = None
    fetched_at: str
    content_type: str | None = None
    checksum_sha256: str
    storage_path: str
    parser_hint: str | None = None


class ParsedSummaryResponse(BaseModel):
    title: str | None = None
    headings: list[str] = Field(default_factory=list)
    heading_count: int = 0


class FetchSnapshotRequest(BaseModel):
    source_slug: str
    url: str
    title: str | None = None
    season: int | None = None
    team_id: int | None = None
    conference_code: str | None = None
    parser_hint: str | None = None
    published_at: str | None = None


class FetchSnapshotResponse(BaseModel):
    snapshot: SnapshotResponse
    parsed_summary: ParsedSummaryResponse


class TournamentSyncRequest(BaseModel):
    season: int = Field(ge=2000, le=2100)
    ncaa_season_year: int | None = Field(default=None, ge=1999, le=2099)


class TournamentSummaryResponse(BaseModel):
    id: int
    slug: str
    season: int
    ncaa_season_year: int | None = None
    title: str
    division: str
    gender: str
    official_bracket_url: str | None = None
    team_stats_url: str | None = None
    game_count: int
    team_stat_count: int


class TournamentSyncResponse(BaseModel):
    season: int
    ncaa_season_year: int
    tournament_id: int
    bracket_snapshot: SnapshotResponse
    team_stats_snapshot: SnapshotResponse
    bracket_summary: dict[str, int]
    team_stats_summary: dict[str, str | int | None]


class TournamentGameTeamResponse(BaseModel):
    id: int
    tournament_game_id: int
    slot_number: int
    team_id: int | None = None
    ncaa_team_id: str | None = None
    display_name: str | None = None
    short_name: str | None = None
    seo_name: str | None = None
    nickname: str | None = None
    seed: int | None = None
    color: str | None = None
    wins: int | None = None
    losses: int | None = None
    score: int | None = None
    is_top: bool
    is_home: bool
    is_winner: bool


class TournamentGameResponse(BaseModel):
    id: int
    bracket_id: int
    contest_id: int | None = None
    championship_id: int | None = None
    start_date: str | None = None
    start_time_epoch: int | None = None
    has_start_time: bool
    game_state: str | None = None
    game_state_code: int | None = None
    gamestate_display: str | None = None
    status_code_display: str | None = None
    current_period: str | None = None
    contest_clock: str | None = None
    period: int | None = None
    victor_game_position: str | None = None
    victor_bracket_id: int | None = None
    broadcaster_id: str | None = None
    broadcaster_name: str | None = None
    venue_id: str | None = None
    venue_name: str | None = None
    winner_of_json: str
    source_document_id: int | None = None
    round_number: int
    round_title: str
    round_subtitle: str | None = None
    round_label: str | None = None
    region_section_id: int | None = None
    region_position: str | None = None
    region_title: str | None = None
    region_abbreviation: str | None = None
    teams: list[TournamentGameTeamResponse] = Field(default_factory=list)


class TeamStatSnapshotResponse(BaseModel):
    id: int
    team_id: int
    ncaa_team_id: str | None = None
    display_name: str
    short_name: str | None = None
    season: int
    as_of_date: str
    metric_set: str
    seed: int | None = None
    market: str | None = None
    netranking: int | None = None
    awp: float | None = None
    sos: float | None = None
    values_json: str
    source_document_id: int | None = None


class SourceWatchCreateRequest(BaseModel):
    source_slug: str
    url: str
    label: str
    watch_type: str = "document"
    parser_hint: str | None = None
    team_id: int | None = None
    season: int | None = Field(default=None, ge=2000, le=2100)
    conference_code: str | None = None
    poll_interval_minutes: int = Field(default=60, ge=5, le=10080)
    active: bool = True


class SourceWatchResponse(BaseModel):
    id: int
    source_slug: str
    source_name: str
    team_id: int | None = None
    team_display_name: str | None = None
    season: int | None = None
    conference_code: str | None = None
    label: str
    url: str
    watch_type: str
    parser_hint: str | None = None
    poll_interval_minutes: int
    active: bool
    last_snapshot_id: int | None = None
    last_checked_at: str | None = None
    last_changed_at: str | None = None
    last_status_code: int | None = None
    last_error: str | None = None
    created_at: str
    updated_at: str


class SourceWatchRunResponse(BaseModel):
    id: int
    watch_id: int
    watch_label: str
    started_at: str
    finished_at: str | None = None
    outcome: str
    status_code: int | None = None
    snapshot_id: int | None = None
    checksum_sha256: str | None = None
    error_text: str | None = None


class SourceWatchRunRequest(BaseModel):
    limit: int = Field(default=10, ge=1, le=100)


class SourceWatchSeedRequest(BaseModel):
    season: int = Field(ge=2000, le=2100)
    poll_interval_minutes: int = Field(default=240, ge=5, le=10080)


class StreamHealthIssueResponse(BaseModel):
    watch_id: int
    label: str
    url: str
    health_status: str
    poll_interval_minutes: int
    last_checked_at: str | None = None
    last_status_code: int | None = None
    last_error: str | None = None


class StreamHealthResponse(BaseModel):
    checked_at: str
    status: str
    active_watch_count: int
    healthy_watch_count: int
    overdue_watch_count: int
    error_watch_count: int
    pending_watch_count: int
    problem_watches: list[StreamHealthIssueResponse] = Field(default_factory=list)


class DataCheckpointCreateRequest(BaseModel):
    label: str = Field(min_length=1, max_length=120)
    note: str | None = Field(default=None, max_length=500)
    active_only: bool = True


class DataCheckpointResponse(BaseModel):
    id: int
    label: str
    note: str | None = None
    active_watch_count: int
    captured_watch_count: int
    created_at: str


class DataCheckpointEntryResponse(BaseModel):
    id: int
    checkpoint_id: int
    watch_id: int
    watch_label: str
    url: str
    watch_type: str
    source_slug: str
    snapshot_id: int | None = None
    status_code: int | None = None
    error_text: str | None = None
    captured_at: str


class DataCheckpointDetailResponse(BaseModel):
    checkpoint: DataCheckpointResponse
    entries: list[DataCheckpointEntryResponse] = Field(default_factory=list)


class TournamentRefreshSummaryResponse(BaseModel):
    season: int
    ncaa_season_year: int
    tournament_id: int
    bracket_summary: dict[str, int]
    team_stats_summary: dict[str, str | int | None]


class StreamRefreshRequest(BaseModel):
    force_all_watches: bool = True
    include_tournament_sync: bool = True
    season: int | None = Field(default=None, ge=2000, le=2100)
    ncaa_season_year: int | None = Field(default=None, ge=1999, le=2099)
    create_checkpoint: bool = True
    checkpoint_label: str | None = Field(default=None, max_length=120)


class StreamRefreshResponse(BaseModel):
    status: str
    refreshed_watch_count: int
    watch_results: list[SourceWatchRunResponse] = Field(default_factory=list)
    tournament_sync: TournamentRefreshSummaryResponse | None = None
    checkpoint: DataCheckpointResponse | None = None
    stream_health: StreamHealthResponse


class TeamCreateRequest(BaseModel):
    display_name: str
    ncaa_team_id: str | None = None
    school_slug: str | None = None
    short_name: str | None = None
    conference: str | None = None
    division: str = "D1"
    official_site_url: str | None = None
    ncaa_stats_url: str | None = None
    active: bool = True


class TeamResponse(BaseModel):
    id: int
    ncaa_team_id: str | None = None
    school_slug: str | None = None
    display_name: str
    short_name: str | None = None
    conference: str | None = None
    division: str
    official_site_url: str | None = None
    ncaa_stats_url: str | None = None
    active: bool


class TeamProfileResponse(BaseModel):
    rating: float
    offense: float
    defense: float
    tempo: float
    experience: int


class BracketTeamResponse(BaseModel):
    name: str
    seed: int
    region: str
    profile: TeamProfileResponse


class MatchupExplanationResponse(BaseModel):
    summary: str
    factors: list[str]


class MatchupPredictionResultResponse(BaseModel):
    predicted_winner_name: str
    predicted_winner_team_id: int | None = None
    predicted_at: str
    official_winner_name: str | None = None
    official_winner_team_id: int | None = None
    evaluated_at: str | None = None
    was_correct: bool | None = None


class MatchupStateResponse(BaseModel):
    status: str
    label: str
    is_official: bool
    team_a_score: int | None = None
    team_b_score: int | None = None
    current_period: str | None = None
    contest_clock: str | None = None


class MatchupResponse(BaseModel):
    id: str
    round_number: int
    round_label: str
    region: str
    team_a: BracketTeamResponse
    team_b: BracketTeamResponse
    predicted_winner: BracketTeamResponse
    win_probability: float
    simulated_win_pct: float
    state: MatchupStateResponse
    explanation: MatchupExplanationResponse
    prediction_result: MatchupPredictionResultResponse | None = None


class RoundResponse(BaseModel):
    slug: str
    label: str
    matchups: list[MatchupResponse]


class RegionBracketResponse(BaseModel):
    name: str
    rounds: list[RoundResponse]


class SimulationSettingsResponse(BaseModel):
    selected_simulations: int
    optimal_simulations: int
    requested_simulations: int | None = None
    auto_mode: bool
    auto_simulation_cap: int
    target_margin_pct: float
    evaluated_games: int
    summary: str


class TournamentBracketResponse(BaseModel):
    simulations: int
    simulation_settings: SimulationSettingsResponse
    regions: list[RegionBracketResponse]
    finals: list[RoundResponse]


class SourceCoverageTeamReadinessResponse(BaseModel):
    team_id: int
    display_name: str
    team_stats_present: bool
    lineup_context_present: bool


class SourceCoverageReadinessResponse(BaseModel):
    season: int
    total_teams: int
    registered_sources: list[str] = Field(default_factory=list)
    missing_sources: list[str] = Field(default_factory=list)
    configured_watch_count: int
    required_watch_count: int
    missing_watch_labels: list[str] = Field(default_factory=list)
    teams_with_team_stats: int
    teams_with_lineup_context: int
    ready: bool
    missing_teams: list[SourceCoverageTeamReadinessResponse] = Field(default_factory=list)


class BracketEvaluationRoundResponse(BaseModel):
    round_number: int
    round_label: str
    games: int
    pick_accuracy: float
    average_brier: float
    favorite_win_rate: float
    favorite_expectation: float
    calibration_bias: float


class BracketEvaluationSeedGapResponse(BaseModel):
    bucket: str
    games: int
    pick_accuracy: float
    favorite_win_rate: float
    favorite_expectation: float
    calibration_bias: float


class BracketCalibrationResponse(BaseModel):
    overall_bias: float
    round_biases: dict[int, float]
    seed_gap_biases: dict[str, float]


class BracketEvaluationResponse(BaseModel):
    season: int
    evaluated_games: int
    correct_picks: int
    pick_accuracy: float
    average_brier: float
    average_log_loss: float
    favorite_win_rate: float
    round_metrics: list[BracketEvaluationRoundResponse] = Field(default_factory=list)
    seed_gap_metrics: list[BracketEvaluationSeedGapResponse] = Field(default_factory=list)
    calibration: BracketCalibrationResponse
    simulation_settings: SimulationSettingsResponse


class ModelActivityRunResponse(BaseModel):
    id: int
    season: int
    simulations: int
    model_version: str
    matchup_count: int
    created_at: str


class ModelActivityMonitorResponse(BaseModel):
    captured_at: str
    model_version: str | None = None
    evaluated_games: int
    correct_picks: int
    pick_accuracy: float
    average_brier: float
    average_log_loss: float
    meets_target: bool
    calibration_ready: bool
    tuning_sample_size: int
    lineup_feature_coverage_pct: float
    simulation_settings: SimulationSettingsResponse | None = None


class ModelActivityResponse(BaseModel):
    season: int
    run_count: int
    stored_matchup_count: int
    current_prediction_count: int
    evaluated_prediction_count: int
    latest_run_at: str | None = None
    recent_runs: list[ModelActivityRunResponse] = Field(default_factory=list)
    latest_monitor: ModelActivityMonitorResponse | None = None
