export type TeamProfile = {
  rating: number
  offense: number
  defense: number
  tempo: number
  experience: number
}

export type BracketTeam = {
  name: string
  seed: number
  region: string
  profile: TeamProfile
}

export type MatchupState = {
  status: "scheduled" | "live" | "final"
  label: string
  is_official: boolean
  team_a_score: number | null
  team_b_score: number | null
  current_period: string | null
  contest_clock: string | null
}

export type MatchupExplanation = {
  summary: string
  factors: string[]
}

export type MatchupPredictionResult = {
  predicted_winner_name: string
  predicted_winner_team_id: number | null
  predicted_at: string
  official_winner_name: string | null
  official_winner_team_id: number | null
  evaluated_at: string | null
  was_correct: boolean | null
}

export type Matchup = {
  id: string
  round_number: number
  round_label: string
  region: string
  team_a: BracketTeam
  team_b: BracketTeam
  predicted_winner: BracketTeam
  win_probability: number
  simulated_win_pct: number
  state: MatchupState
  explanation: MatchupExplanation
  prediction_result: MatchupPredictionResult | null
}

export type MatchupConnections = {
  previous: Matchup[]
  next: Matchup[]
}

export type Round = {
  slug: string
  label: string
  matchups: Matchup[]
}

export type RegionBracket = {
  name: string
  rounds: Round[]
}

export type TournamentBracket = {
  simulations: number
  simulation_settings: SimulationSettings
  regions: RegionBracket[]
  finals: Round[]
}

export type SimulationSettings = {
  selected_simulations: number
  optimal_simulations: number
  requested_simulations: number | null
  auto_mode: boolean
  auto_simulation_cap: number
  target_margin_pct: number
  evaluated_games: number
  summary: string
}

export type BracketEvaluation = {
  season: number
  evaluated_games: number
  correct_picks: number
  pick_accuracy: number
  average_brier: number
  average_log_loss: number
  favorite_win_rate: number
  simulation_settings: SimulationSettings
}

export type ModelActivityRun = {
  id: number
  season: number
  simulations: number
  model_version: string
  matchup_count: number
  created_at: string
}

export type ModelActivityMonitor = {
  captured_at: string
  model_version: string | null
  evaluated_games: number
  correct_picks: number
  pick_accuracy: number
  average_brier: number
  average_log_loss: number
  meets_target: boolean
  calibration_ready: boolean
  tuning_sample_size: number
  lineup_feature_coverage_pct: number
  simulation_settings: SimulationSettings | null
}

export type ModelActivity = {
  season: number
  run_count: number
  stored_matchup_count: number
  current_prediction_count: number
  evaluated_prediction_count: number
  latest_run_at: string | null
  recent_runs: ModelActivityRun[]
  latest_monitor: ModelActivityMonitor | null
}

export type StreamHealth = {
  checked_at: string
  status: string
  active_watch_count: number
  healthy_watch_count: number
  overdue_watch_count: number
  error_watch_count: number
  pending_watch_count: number
}

export type ClientState = {
  checked_at: string
  season: number | null
  board_revision: string | null
  backend_loaded_revision: string
  backend_source_revision: string
  frontend_revision: string | null
  restart_required: boolean
}

export type Watch = {
  id: number
  label: string
  watch_type: string
}

export type WatchRun = {
  id: number
  watch_label: string
  started_at: string
  finished_at: string | null
  outcome: string
  snapshot_id: number | null
}

export type Checkpoint = {
  id: number
  label: string
  created_at: string
  captured_watch_count: number
}

export type TournamentSummary = {
  id: number
  season: number
  title: string
  game_count: number
  team_stat_count: number
}

export type OperationsPayload = {
  watches: Watch[]
  watchRuns: WatchRun[]
  checkpoints: Checkpoint[]
  tournaments: TournamentSummary[]
}

export type StreamRefreshResponse = {
  status: string
  refreshed_watch_count: number
}

export type LiveReport = {
  id: string
  matchupId: string
  title: string
  message: string
  createdAt: string
  tone: "correct" | "wrong" | "live" | "info"
}
