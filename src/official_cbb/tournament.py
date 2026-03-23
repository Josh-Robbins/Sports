from __future__ import annotations

import json
import math
import random
from dataclasses import dataclass
from typing import Any

from .store import OfficialCBBStore, utc_now_iso

REGION_ORDER = ["EAST", "WEST", "SOUTH", "MIDWEST"]
MAIN_BRACKET_START_ROUND = 2
MODEL_VERSION = "tournament-sim-v4"
TARGET_PREGAME_ACCURACY = 0.75
AUTO_SIMULATION_CAP = 10000
MIN_AUTO_SIMULATIONS = 500
MIN_TUNING_OBSERVATIONS = 8
MIN_CALIBRATION_EVALUATIONS = 8
MIN_BUCKET_CALIBRATION_EVALUATIONS = 4
DEFAULT_MODEL_WEIGHTS = {
    "rating": 0.62,
    "offense": 0.16,
    "defense": 0.12,
    "seed": 0.45,
    "experience": 0.75,
}

LEGACY_FIRST_ROUND = {
    "EAST": [
        ("Duke", 1, "Siena", 16),
        ("Ohio St.", 8, "TCU", 9),
    ],
    "WEST": [
        ("Houston", 1, "Longwood", 16),
        ("Texas", 8, "Florida", 9),
    ],
    "SOUTH": [
        ("Auburn", 1, "Howard", 16),
        ("Kansas", 8, "Virginia", 9),
    ],
    "MIDWEST": [
        ("Purdue", 1, "Samford", 16),
        ("Illinois", 8, "Seton Hall", 9),
    ],
}


@dataclass(slots=True)
class TeamProfile:
    rating: float
    offense: float
    defense: float
    tempo: float
    experience: int


@dataclass(slots=True)
class MatchupState:
    status: str
    label: str
    is_official: bool
    team_a_score: int | None = None
    team_b_score: int | None = None
    current_period: str | None = None
    contest_clock: str | None = None


@dataclass(slots=True)
class OfficialTournamentResult:
    round_number: int
    opponent_name: str
    opponent_seed: int
    opponent_team_id: int | None
    team_score: int
    opponent_score: int


@dataclass(slots=True)
class TournamentContext:
    season: int
    games: list[dict[str, Any]]
    games_by_bracket: dict[int, dict[str, Any]]
    teams_by_bracket: dict[int, list[dict[str, Any]]]
    children_by_parent: dict[int, list[dict[str, Any]]]
    stats_by_team_id: dict[int, dict[str, Any]]
    stats_by_name: dict[str, dict[str, Any]]
    lineup_features_by_team_id: dict[int, dict[str, Any]]
    official_results_by_team: dict[str, list[OfficialTournamentResult]]
    latest_prediction_by_game_id: dict[int, dict[str, Any]]


@dataclass(slots=True)
class EvaluatedMatchup:
    round_number: int
    round_label: str
    seed_gap_bucket: str
    favorite_win_probability: float
    favorite_outcome: float
    favorite_won: bool
    predicted_winner_correct: bool


@dataclass(slots=True)
class CompletedGameObservation:
    rating_gap: float
    offense_gap: float
    defense_gap: float
    seed_gap: float
    experience_gap: float
    team_a_outcome: float


class TournamentService:
    def __init__(
        self,
        simulations: int | None = None,
        store: OfficialCBBStore | None = None,
        season: int | None = None,
    ) -> None:
        self.requested_simulations = simulations
        self.simulations = simulations or AUTO_SIMULATION_CAP
        self.store = store
        self.season = season
        self._calibration_model: dict[str, Any] | None = None
        self._model_tuning: dict[str, Any] | None = None
        self._simulation_settings: dict[str, Any] | None = None

    def build_bracket(self, *, persist_predictions: bool = True) -> dict[str, Any]:
        if self.store is not None:
            stored = self._build_from_store(persist_predictions=persist_predictions)
            if stored is not None:
                return stored
        return self._build_legacy_bracket()

    def evaluate_bracket(self) -> dict[str, Any] | None:
        context = self._load_tournament_context()
        if context is None:
            return None
        self._model_tuning = self._fit_model_weights(context)
        self._refresh_prediction_evaluations(context)
        context.latest_prediction_by_game_id = self._latest_prediction_by_game_id(context.season)
        self._calibration_model = self._build_calibration_model(context)
        self._simulation_settings = self._resolve_simulation_settings(context)
        self._persist_model_monitor(context)
        if self._calibration_model is None:
            return {
                "season": context.season,
                "evaluated_games": 0,
                "correct_picks": 0,
                "pick_accuracy": 0.0,
                "average_brier": 0.0,
                "average_log_loss": 0.0,
                "favorite_win_rate": 0.0,
                "round_metrics": [],
                "seed_gap_metrics": [],
                "calibration": {
                    "overall_bias": 0.0,
                    "round_biases": {},
                    "seed_gap_biases": {},
                },
                "simulation_settings": self._simulation_settings,
            }
        return {
            "season": context.season,
            "evaluated_games": self._calibration_model["evaluated_games"],
            "correct_picks": self._calibration_model["correct_picks"],
            "pick_accuracy": round(self._calibration_model["pick_accuracy"], 4),
            "average_brier": round(self._calibration_model["average_brier"], 4),
            "average_log_loss": round(self._calibration_model["average_log_loss"], 4),
            "favorite_win_rate": round(self._calibration_model["favorite_win_rate"], 4),
            "round_metrics": self._calibration_model["round_metrics"],
            "seed_gap_metrics": self._calibration_model["seed_gap_metrics"],
            "calibration": {
                "overall_bias": round(self._calibration_model["overall_bias"], 4),
                "round_biases": {
                    key: round(value, 4)
                    for key, value in self._calibration_model["round_biases"].items()
                },
                "seed_gap_biases": {
                    key: round(value, 4)
                    for key, value in self._calibration_model["seed_gap_biases"].items()
                },
            },
            "simulation_settings": self._simulation_settings,
        }

    def _build_from_store(self, *, persist_predictions: bool) -> dict[str, Any] | None:
        context = self._load_tournament_context()
        if context is None:
            return None
        self._model_tuning = self._fit_model_weights(context)
        self._refresh_prediction_evaluations(context)
        context.latest_prediction_by_game_id = self._latest_prediction_by_game_id(context.season)
        self._calibration_model = self._build_calibration_model(context)
        self._simulation_settings = self._resolve_simulation_settings(context)
        self._persist_model_monitor(context)

        cache: dict[int, dict[str, Any]] = {}

        def build_game(bracket_id: int) -> dict[str, Any] | None:
            cached = cache.get(bracket_id)
            if cached is not None:
                return cached

            game = context.games_by_bracket.get(bracket_id)
            if game is None:
                return None

            region = self._clean_region(game.get("region_title"))
            round_number = int(game["round_number"])
            round_label = str(game["round_title"])

            child_games = sorted(
                context.children_by_parent.get(bracket_id, []),
                key=lambda row: self._victor_position_sort(row.get("victor_game_position")),
            )
            slots = sorted(
                context.teams_by_bracket.get(bracket_id, []),
                key=lambda row: int(row["slot_number"]),
            )

            if len(slots) >= 2:
                team_a = self._team_from_slot(
                    slots[0],
                    region,
                    round_number,
                    context.stats_by_team_id,
                    context.stats_by_name,
                    context.lineup_features_by_team_id,
                    context.official_results_by_team,
                )
                team_b = self._team_from_slot(
                    slots[1],
                    region,
                    round_number,
                    context.stats_by_team_id,
                    context.stats_by_name,
                    context.lineup_features_by_team_id,
                    context.official_results_by_team,
                )
            elif len(child_games) >= 2:
                left = build_game(int(child_games[0]["bracket_id"]))
                right = build_game(int(child_games[1]["bracket_id"]))
                if left is None or right is None:
                    return None
                team_a = self._team_from_identity(
                    name=str(left["predicted_winner"]["name"]),
                    seed=int(left["predicted_winner"]["seed"]),
                    region=region or str(left["predicted_winner"]["region"]),
                    current_round_number=round_number,
                    stats_by_team_id=context.stats_by_team_id,
                    stats_by_name=context.stats_by_name,
                    lineup_features_by_team_id=context.lineup_features_by_team_id,
                    official_results_by_team=context.official_results_by_team,
                    team_id=left["predicted_winner"].get("team_id"),
                )
                team_b = self._team_from_identity(
                    name=str(right["predicted_winner"]["name"]),
                    seed=int(right["predicted_winner"]["seed"]),
                    region=region or str(right["predicted_winner"]["region"]),
                    current_round_number=round_number,
                    stats_by_team_id=context.stats_by_team_id,
                    stats_by_name=context.stats_by_name,
                    lineup_features_by_team_id=context.lineup_features_by_team_id,
                    official_results_by_team=context.official_results_by_team,
                    team_id=right["predicted_winner"].get("team_id"),
                )
            else:
                return None

            if team_a["name"] == team_b["name"]:
                return None

            locked_winner, locked_summary = self._locked_result(game, slots)
            state = self._matchup_state(game, slots, locked_winner)
            prediction_result = context.latest_prediction_by_game_id.get(int(game["id"]))
            matchup = self._project_matchup(
                matchup_id=f"game-{bracket_id}",
                round_number=round_number,
                round_label=round_label,
                region=region or "National",
                team_a=team_a,
                team_b=team_b,
                locked_winner=locked_winner,
                locked_summary=locked_summary,
                state=state,
                prediction_result=self._prediction_result_payload(prediction_result),
            )
            cache[bracket_id] = matchup
            return matchup

        regions: list[dict[str, Any]] = []
        for region_name in REGION_ORDER:
            rounds: list[dict[str, Any]] = []
            for stored_round, slug, label in [
                (2, "first-round", "First Round"),
                (3, "second-round", "Second Round"),
                (4, "sweet-16", "Sweet 16"),
                (5, "elite-eight", "Elite Eight"),
            ]:
                matchups = [
                    build_game(int(game["bracket_id"]))
                    for game in context.games
                    if int(game["round_number"]) == stored_round
                    and self._clean_region(game.get("region_title")) == region_name
                ]
                materialized = [matchup for matchup in matchups if matchup is not None]
                if materialized:
                    rounds.append(
                        {
                            "slug": slug,
                            "label": label,
                            "matchups": materialized,
                        }
                    )
            if rounds:
                regions.append({"name": region_name.title(), "rounds": rounds})

        finals: list[dict[str, Any]] = []
        for stored_round, slug, label in [
            (6, "final-four", "Final Four"),
            (7, "championship", "Championship"),
        ]:
            matchups = [
                build_game(int(game["bracket_id"]))
                for game in context.games
                if int(game["round_number"]) == stored_round
            ]
            materialized = [matchup for matchup in matchups if matchup is not None]
            if materialized:
                finals.append({"slug": slug, "label": label, "matchups": materialized})

        if not regions and not finals:
            return None

        bracket = {
            "simulations": self.simulations,
            "simulation_settings": self._simulation_settings,
            "regions": regions,
            "finals": finals,
        }
        if persist_predictions:
            self._persist_prediction_run(context, bracket)
        return bracket

    def _load_tournament_context(self) -> TournamentContext | None:
        season = self._resolve_season()
        if season is None or self.store is None:
            return None

        games = [
            dict(row)
            for row in self.store.list_tournament_games(season)
            if int(row["round_number"]) >= MAIN_BRACKET_START_ROUND
        ]
        if not games:
            return None

        teams = [dict(row) for row in self.store.list_tournament_game_teams(season)]
        stat_rows = [dict(row) for row in self.store.list_team_stat_snapshots(season, limit=500)]
        games_by_bracket = {int(game["bracket_id"]): game for game in games}
        teams_by_bracket: dict[int, list[dict[str, Any]]] = {}
        for row in teams:
            teams_by_bracket.setdefault(int(row["bracket_id"]), []).append(row)

        children_by_parent: dict[int, list[dict[str, Any]]] = {}
        for game in games:
            parent_id = game["victor_bracket_id"]
            if parent_id is None:
                continue
            children_by_parent.setdefault(int(parent_id), []).append(game)

        stats_by_team_id = {int(row["team_id"]): row for row in stat_rows}
        stats_by_name = {
            self._normalize_name(str(row["display_name"])): row
            for row in stat_rows
        }
        lineup_feature_rows = [
            dict(row)
            for row in self.store.list_latest_derived_feature_snapshots(
                season=season,
                feature_set="team_lineup_context",
            )
        ]
        lineup_features_by_team_id = {
            int(row["entity_id"]): self._decode_values(row.get("values_json"))
            for row in lineup_feature_rows
        }
        official_results_by_team = self._official_results_by_team(games, teams_by_bracket)
        latest_prediction_by_game_id = self._latest_prediction_by_game_id(season)
        return TournamentContext(
            season=season,
            games=games,
            games_by_bracket=games_by_bracket,
            teams_by_bracket=teams_by_bracket,
            children_by_parent=children_by_parent,
            stats_by_team_id=stats_by_team_id,
            stats_by_name=stats_by_name,
            lineup_features_by_team_id=lineup_features_by_team_id,
            official_results_by_team=official_results_by_team,
            latest_prediction_by_game_id=latest_prediction_by_game_id,
        )

    def _latest_prediction_by_game_id(self, season: int) -> dict[int, dict[str, Any]]:
        if self.store is None:
            return {}
        return {
            int(row["tournament_game_id"]): dict(row)
            for row in self.store.list_latest_pregame_predictions(season)
        }

    def _persist_prediction_run(
        self,
        context: TournamentContext,
        bracket: dict[str, Any],
    ) -> None:
        if self.store is None:
            return

        matchups: list[dict[str, Any]] = []
        for round_group in bracket.get("finals", []):
            matchups.extend(round_group.get("matchups", []))
        for region in bracket.get("regions", []):
            for round_group in region.get("rounds", []):
                matchups.extend(round_group.get("matchups", []))

        pending_rows: list[dict[str, Any]] = []
        for matchup in matchups:
            state = matchup.get("state", {})
            if bool(state.get("is_official")):
                continue
            bracket_id = self._parse_matchup_bracket_id(matchup.get("id"))
            if bracket_id is None:
                continue
            game = context.games_by_bracket.get(bracket_id)
            if game is None:
                continue
            team_a = matchup["team_a"]
            team_b = matchup["team_b"]
            predicted_winner = matchup["predicted_winner"]
            pending_rows.append(
                {
                    "tournament_game_id": int(game["id"]),
                    "bracket_id": bracket_id,
                    "round_number": int(game["round_number"]),
                    "round_label": str(game["round_title"]),
                    "region": str(matchup.get("region") or "National"),
                    "team_a_team_id": team_a.get("team_id"),
                    "team_a_name": str(team_a["name"]),
                    "team_a_seed": int(team_a["seed"]),
                    "team_b_team_id": team_b.get("team_id"),
                    "team_b_name": str(team_b["name"]),
                    "team_b_seed": int(team_b["seed"]),
                    "predicted_winner_team_id": predicted_winner.get("team_id"),
                    "predicted_winner_name": str(predicted_winner["name"]),
                    "predicted_winner_seed": int(predicted_winner["seed"]),
                    "favorite_team_id": predicted_winner.get("team_id"),
                    "favorite_team_name": str(predicted_winner["name"]),
                    "favorite_win_probability": float(matchup["win_probability"]),
                    "simulated_win_pct": float(matchup["simulated_win_pct"]),
                    "seed_gap_bucket": self._seed_gap_bucket(
                        abs(int(team_a["seed"]) - int(team_b["seed"]))
                    ),
                    "state_status": str(state.get("status") or "scheduled"),
                    "state_label": str(state.get("label") or matchup.get("round_label") or ""),
                    "state_is_official": False,
                    "explanation_summary": str(
                        matchup.get("explanation", {}).get("summary") or ""
                    ),
                }
            )

        if not pending_rows:
            return

        run_id = self.store.create_bracket_prediction_run(
            season=context.season,
            simulations=self.simulations,
            model_version=MODEL_VERSION,
            calibration_summary=self._calibration_summary_payload(),
        )
        self.store.record_bracket_prediction_matchups(run_id=run_id, matchups=pending_rows)

    def _refresh_prediction_evaluations(self, context: TournamentContext) -> None:
        if self.store is None:
            return

        predictions = self.store.list_latest_pregame_predictions(context.season)
        for prediction_row in predictions:
            bracket_id = int(prediction_row["bracket_id"])
            game = context.games_by_bracket.get(bracket_id)
            if game is None:
                continue
            slots = sorted(
                context.teams_by_bracket.get(bracket_id, []),
                key=lambda row: int(row["slot_number"]),
            )
            if len(slots) < 2:
                continue

            locked_winner_name, _locked_summary = self._locked_result(game, slots)
            if locked_winner_name is None:
                continue

            winning_slot = next(
                (
                    slot
                    for slot in slots
                    if bool(slot.get("is_winner"))
                ),
                None,
            )
            official_winner_team_id = (
                int(winning_slot["team_id"])
                if winning_slot is not None and winning_slot.get("team_id") is not None
                else None
            )
            favorite_probability = float(prediction_row["favorite_win_probability"])
            favorite_team_name = str(prediction_row["favorite_team_name"])
            favorite_won = self._normalize_name(favorite_team_name) == self._normalize_name(
                locked_winner_name
            )
            favorite_outcome = 1.0 if favorite_won else 0.0
            predicted_winner_name = str(prediction_row["predicted_winner_name"])
            predicted_correct = self._normalize_name(
                predicted_winner_name
            ) == self._normalize_name(locked_winner_name)
            log_loss = -math.log(
                max(
                    1e-6,
                    favorite_probability if favorite_won else 1 - favorite_probability,
                )
            )
            self.store.upsert_bracket_prediction_evaluation(
                prediction_matchup_id=int(prediction_row["id"]),
                tournament_game_id=int(prediction_row["tournament_game_id"]),
                season=context.season,
                bracket_id=bracket_id,
                round_number=int(prediction_row["round_number"]),
                round_label=str(prediction_row["round_label"]),
                seed_gap_bucket=str(prediction_row["seed_gap_bucket"]),
                official_winner_name=locked_winner_name,
                official_winner_team_id=official_winner_team_id,
                predicted_winner_name=predicted_winner_name,
                predicted_winner_team_id=(
                    int(prediction_row["predicted_winner_team_id"])
                    if prediction_row["predicted_winner_team_id"] is not None
                    else None
                ),
                predicted_winner_correct=predicted_correct,
                favorite_team_name=favorite_team_name,
                favorite_team_id=(
                    int(prediction_row["favorite_team_id"])
                    if prediction_row["favorite_team_id"] is not None
                    else None
                ),
                favorite_win_probability=favorite_probability,
                favorite_outcome=favorite_outcome,
                favorite_won=favorite_won,
                brier_score=(favorite_probability - favorite_outcome) ** 2,
                log_loss=log_loss,
            )

    def _prediction_result_payload(
        self,
        prediction_row: dict[str, Any] | None,
    ) -> dict[str, Any] | None:
        if prediction_row is None:
            return None

        was_correct = prediction_row.get("predicted_winner_correct")
        return {
            "predicted_winner_name": str(prediction_row["predicted_winner_name"]),
            "predicted_winner_team_id": (
                int(prediction_row["predicted_winner_team_id"])
                if prediction_row.get("predicted_winner_team_id") is not None
                else None
            ),
            "predicted_at": str(prediction_row["predicted_at"]),
            "official_winner_name": (
                str(prediction_row["official_winner_name"])
                if prediction_row.get("official_winner_name") is not None
                else None
            ),
            "official_winner_team_id": (
                int(prediction_row["official_winner_team_id"])
                if prediction_row.get("official_winner_team_id") is not None
                else None
            ),
            "evaluated_at": (
                str(prediction_row["evaluated_at"])
                if prediction_row.get("evaluated_at") is not None
                else None
            ),
            "was_correct": None if was_correct is None else bool(was_correct),
        }

    def _stored_prediction_evaluations(
        self,
        season: int,
    ) -> list[EvaluatedMatchup]:
        if self.store is None:
            return []
        evaluations: list[EvaluatedMatchup] = []
        for row in self.store.list_bracket_prediction_evaluations(season):
            evaluations.append(
                EvaluatedMatchup(
                    round_number=int(row["round_number"]),
                    round_label=str(row["round_label"]),
                    seed_gap_bucket=str(row["seed_gap_bucket"]),
                    favorite_win_probability=float(row["favorite_win_probability"]),
                    favorite_outcome=float(row["favorite_outcome"]),
                    favorite_won=bool(row["favorite_won"]),
                    predicted_winner_correct=bool(row["predicted_winner_correct"]),
                )
            )
        return evaluations

    def _calibration_summary_payload(self) -> dict[str, Any]:
        if self._calibration_model is None:
            return {}
        return {
            "evaluated_games": int(self._calibration_model["evaluated_games"]),
            "overall_bias": round(float(self._calibration_model["overall_bias"]), 6),
            "round_biases": {
                str(key): round(float(value), 6)
                for key, value in self._calibration_model["round_biases"].items()
            },
            "seed_gap_biases": {
                str(key): round(float(value), 6)
                for key, value in self._calibration_model["seed_gap_biases"].items()
            },
        }

    def _default_simulation_settings(self) -> dict[str, Any]:
        selected = self.requested_simulations or AUTO_SIMULATION_CAP
        return {
            "selected_simulations": int(selected),
            "optimal_simulations": min(int(selected), AUTO_SIMULATION_CAP),
            "requested_simulations": self.requested_simulations,
            "auto_mode": self.requested_simulations is None,
            "auto_simulation_cap": AUTO_SIMULATION_CAP,
            "target_margin_pct": 0.0,
            "evaluated_games": 0,
            "summary": "Auto simulation guidance is waiting for stored tournament context.",
        }

    def _round_simulation_count(self, value: int) -> int:
        bounded = max(MIN_AUTO_SIMULATIONS, min(AUTO_SIMULATION_CAP, int(value)))
        if bounded < 2000:
            step = 100
        elif bounded < 5000:
            step = 250
        else:
            step = 500
        return int(math.ceil(bounded / step) * step)

    def _simulation_margin_target(
        self,
        evaluations: list[EvaluatedMatchup],
    ) -> float:
        if not evaluations:
            return 0.035

        accuracy = sum(1 for row in evaluations if row.predicted_winner_correct) / len(evaluations)
        average_log_loss = sum(
            -math.log(
                max(
                    1e-6,
                    (
                        row.favorite_win_probability
                        if row.favorite_won
                        else 1 - row.favorite_win_probability
                    ),
                )
            )
            for row in evaluations
        ) / len(evaluations)
        sample_bonus = min(0.01, len(evaluations) * 0.0005)
        accuracy_bonus = min(0.005, max(0.0, accuracy - 0.5) * 0.02)
        loss_penalty = min(0.008, max(0.0, average_log_loss - 0.45) * 0.05)
        return max(0.015, min(0.05, 0.035 - sample_bonus - accuracy_bonus + loss_penalty))

    def _resolve_simulation_settings(self, context: TournamentContext) -> dict[str, Any]:
        evaluations = self._stored_prediction_evaluations(context.season)
        target_margin = self._simulation_margin_target(evaluations)
        favorite_probabilities: list[float] = []

        for game in context.games:
            slots = sorted(
                context.teams_by_bracket.get(int(game["bracket_id"]), []),
                key=lambda row: int(row["slot_number"]),
            )
            if len(slots) < 2:
                continue

            locked_winner, _locked_summary = self._locked_result(game, slots)
            if locked_winner is not None:
                continue

            round_number = int(game["round_number"])
            region = self._clean_region(game.get("region_title"))
            team_a = self._team_from_slot(
                slots[0],
                region,
                round_number,
                context.stats_by_team_id,
                context.stats_by_name,
                context.lineup_features_by_team_id,
                context.official_results_by_team,
            )
            team_b = self._team_from_slot(
                slots[1],
                region,
                round_number,
                context.stats_by_team_id,
                context.stats_by_name,
                context.lineup_features_by_team_id,
                context.official_results_by_team,
            )
            team_a_win, _calibration_note = self._team_a_win_probability(
                team_a,
                team_b,
                round_number=round_number,
            )
            favorite_probabilities.append(max(team_a_win, 1 - team_a_win))

        if favorite_probabilities:
            worst_variance = max(
                probability * (1 - probability)
                for probability in favorite_probabilities
            )
            required = math.ceil(((1.96**2) * worst_variance) / (target_margin**2))
            optimal_simulations = self._round_simulation_count(required)
            summary = (
                f"Auto picked {optimal_simulations:,} simulations from "
                f"{len(evaluations)} settled game(s) "
                f"to keep Monte Carlo noise near +/-{target_margin * 100:.1f} points "
                "for the tightest open matchup."
            )
        else:
            optimal_simulations = MIN_AUTO_SIMULATIONS
            summary = (
                f"Auto picked {optimal_simulations:,} simulations because there are no unsettled "
                "matchups "
                "that still need Monte Carlo stabilization."
            )

        selected_simulations = (
            int(self.requested_simulations)
            if self.requested_simulations is not None
            else optimal_simulations
        )
        self.simulations = selected_simulations
        return {
            "selected_simulations": selected_simulations,
            "optimal_simulations": optimal_simulations,
            "requested_simulations": self.requested_simulations,
            "auto_mode": self.requested_simulations is None,
            "auto_simulation_cap": AUTO_SIMULATION_CAP,
            "target_margin_pct": round(target_margin * 100, 2),
            "evaluated_games": len(evaluations),
            "summary": summary,
        }

    def _sample_readiness(self, sample_size: int, minimum: int) -> float:
        if minimum <= 0:
            return 1.0
        if sample_size <= 0:
            return 0.0
        return min(1.0, sample_size / minimum)

    def _parse_matchup_bracket_id(self, matchup_id: Any) -> int | None:
        if not isinstance(matchup_id, str) or not matchup_id.startswith("game-"):
            return None
        try:
            return int(matchup_id.split("-", 1)[1])
        except (TypeError, ValueError):
            return None

    def _tuning_payload(self) -> dict[str, Any]:
        if self._model_tuning is None:
            return {
                "sample_size": 0,
                "baseline_log_loss": 0.0,
                "tuned_log_loss": 0.0,
                "weights": dict(DEFAULT_MODEL_WEIGHTS),
            }
        return {
            "sample_size": int(self._model_tuning["sample_size"]),
            "baseline_log_loss": round(float(self._model_tuning["baseline_log_loss"]), 4),
            "tuned_log_loss": round(float(self._model_tuning["tuned_log_loss"]), 4),
            "weights": {
                key: round(float(value), 4)
                for key, value in self._model_tuning["weights"].items()
            },
        }

    def _persist_model_monitor(self, context: TournamentContext) -> None:
        if self.store is None:
            return
        tuning = self._tuning_payload()
        calibration = self._calibration_model or {
            "evaluated_games": 0,
            "correct_picks": 0,
            "pick_accuracy": 0.0,
            "average_brier": 0.0,
            "average_log_loss": 0.0,
            "favorite_win_rate": 0.0,
            "overall_bias": 0.0,
            "round_biases": {},
            "seed_gap_biases": {},
        }
        values = {
            "target_pregame_accuracy": TARGET_PREGAME_ACCURACY,
            "meets_target": float(calibration["pick_accuracy"]) >= TARGET_PREGAME_ACCURACY,
            "evaluated_games": int(calibration["evaluated_games"]),
            "correct_picks": int(calibration["correct_picks"]),
            "pick_accuracy": round(float(calibration["pick_accuracy"]), 4),
            "average_brier": round(float(calibration["average_brier"]), 4),
            "average_log_loss": round(float(calibration["average_log_loss"]), 4),
            "favorite_win_rate": round(float(calibration["favorite_win_rate"]), 4),
            "overall_bias": round(float(calibration["overall_bias"]), 4),
            "round_biases": {
                str(key): round(float(value), 4)
                for key, value in calibration["round_biases"].items()
            },
            "seed_gap_biases": {
                str(key): round(float(value), 4)
                for key, value in calibration["seed_gap_biases"].items()
            },
            "tuning_sample_size": int(tuning["sample_size"]),
            "baseline_log_loss": round(float(tuning["baseline_log_loss"]), 4),
            "tuned_log_loss": round(float(tuning["tuned_log_loss"]), 4),
            "weights": {
                str(key): round(float(value), 4)
                for key, value in tuning["weights"].items()
            },
            "tuning_readiness": round(float(tuning.get("readiness", 0.0)), 4),
            "calibration_ready": bool(calibration.get("calibration_ready", False)),
            "calibration_readiness": round(float(calibration.get("readiness", 0.0)), 4),
            "lineup_feature_coverage_pct": round(
                (
                    len(context.lineup_features_by_team_id)
                    / max(1, len(context.stats_by_team_id))
                )
                * 100,
                2,
            ),
            "model_version": MODEL_VERSION,
            "simulation_settings": self._simulation_settings or self._default_simulation_settings(),
        }
        self.store.record_derived_snapshot(
            entity_type="game",
            entity_id=context.season,
            season=context.season,
            as_of_date=utc_now_iso(),
            feature_set="tournament_model_monitor",
            values=values,
            source_basis=[],
        )

    def _fit_model_weights(self, context: TournamentContext) -> dict[str, Any]:
        observations = self._completed_game_observations(context)
        baseline_loss = self._average_log_loss(observations, DEFAULT_MODEL_WEIGHTS)
        if not observations:
            return {
                "sample_size": 0,
                "baseline_log_loss": 0.0,
                "tuned_log_loss": 0.0,
                "weights": dict(DEFAULT_MODEL_WEIGHTS),
            }

        weights = dict(DEFAULT_MODEL_WEIGHTS)
        current_loss = baseline_loss
        bounds = {
            "rating": (0.25, 1.1),
            "offense": (0.02, 0.45),
            "defense": (0.02, 0.45),
            "seed": (0.08, 0.8),
            "experience": (0.2, 1.25),
        }
        for step in (0.18, 0.1, 0.05):
            improved = True
            while improved:
                improved = False
                for key, _default in DEFAULT_MODEL_WEIGHTS.items():
                    best_value = weights[key]
                    best_loss = current_loss
                    for direction in (-1.0, 1.0):
                        candidate = dict(weights)
                        proposed = weights[key] * (1.0 + (direction * step))
                        lower, upper = bounds[key]
                        candidate[key] = max(lower, min(upper, proposed))
                        loss = self._average_log_loss(observations, candidate)
                        if loss + 1e-6 < best_loss:
                            best_loss = loss
                            best_value = candidate[key]
                    if best_value != weights[key]:
                        weights[key] = best_value
                        current_loss = best_loss
                        improved = True

        readiness = self._sample_readiness(
            len(observations),
            MIN_TUNING_OBSERVATIONS,
        )
        shrink = (len(observations) / (len(observations) + 12)) * readiness
        shrunk_weights = {
            key: default + ((weights[key] - default) * shrink)
            for key, default in DEFAULT_MODEL_WEIGHTS.items()
        }
        tuned_loss = self._average_log_loss(observations, shrunk_weights)
        return {
            "sample_size": len(observations),
            "baseline_log_loss": baseline_loss,
            "tuned_log_loss": tuned_loss,
            "weights": shrunk_weights,
            "readiness": readiness,
        }

    def _completed_game_observations(
        self,
        context: TournamentContext,
    ) -> list[CompletedGameObservation]:
        observations: list[CompletedGameObservation] = []
        for game in context.games:
            slots = sorted(
                context.teams_by_bracket.get(int(game["bracket_id"]), []),
                key=lambda row: int(row["slot_number"]),
            )
            if len(slots) < 2:
                continue

            locked_winner, _locked_summary = self._locked_result(game, slots)
            if locked_winner is None:
                continue

            round_number = int(game["round_number"])
            team_a = self._team_from_slot(
                slots[0],
                self._clean_region(game.get("region_title")),
                round_number,
                context.stats_by_team_id,
                context.stats_by_name,
                context.lineup_features_by_team_id,
                context.official_results_by_team,
            )
            team_b = self._team_from_slot(
                slots[1],
                self._clean_region(game.get("region_title")),
                round_number,
                context.stats_by_team_id,
                context.stats_by_name,
                context.lineup_features_by_team_id,
                context.official_results_by_team,
            )
            observations.append(
                CompletedGameObservation(
                    rating_gap=team_a["profile"]["rating"] - team_b["profile"]["rating"],
                    offense_gap=team_a["profile"]["offense"] - team_b["profile"]["defense"],
                    defense_gap=team_a["profile"]["defense"] - team_b["profile"]["offense"],
                    seed_gap=team_b["seed"] - team_a["seed"],
                    experience_gap=(
                        team_a["profile"]["experience"]
                        - team_b["profile"]["experience"]
                    ),
                    team_a_outcome=1.0 if team_a["name"] == locked_winner else 0.0,
                )
            )
        return observations

    def _average_log_loss(
        self,
        observations: list[CompletedGameObservation],
        weights: dict[str, float],
    ) -> float:
        if not observations:
            return 0.0
        return sum(
            -math.log(
                max(
                    1e-6,
                    self._probability_from_observation(observation, weights)
                    if observation.team_a_outcome >= 0.5
                    else 1 - self._probability_from_observation(observation, weights),
                )
            )
            for observation in observations
        ) / len(observations)

    def _probability_from_observation(
        self,
        observation: CompletedGameObservation,
        weights: dict[str, float],
    ) -> float:
        edge = (
            observation.rating_gap * weights["rating"]
            + observation.offense_gap * weights["offense"]
            + observation.defense_gap * weights["defense"]
            + observation.seed_gap * weights["seed"]
            + observation.experience_gap * weights["experience"]
        )
        probability = 1.0 / (1.0 + math.exp(-(edge / 7.2)))
        return min(0.97, max(0.03, probability))

    def _build_calibration_model(self, context: TournamentContext) -> dict[str, Any] | None:
        evaluations = self._stored_prediction_evaluations(context.season)
        if not evaluations:
            return None

        readiness = self._sample_readiness(
            len(evaluations),
            MIN_CALIBRATION_EVALUATIONS,
        )
        overall_errors = [
            entry.favorite_outcome - entry.favorite_win_probability
            for entry in evaluations
        ]
        correct_picks = sum(1 for entry in evaluations if entry.predicted_winner_correct)
        average_brier = sum(
            (entry.favorite_win_probability - entry.favorite_outcome) ** 2
            for entry in evaluations
        ) / len(evaluations)
        average_log_loss = sum(
            -math.log(
                max(
                    1e-6,
                    (
                        entry.favorite_win_probability
                        if entry.favorite_won
                        else 1 - entry.favorite_win_probability
                    ),
                )
            )
            for entry in evaluations
        ) / len(evaluations)

        round_groups: dict[tuple[int, str], list[EvaluatedMatchup]] = {}
        seed_gap_groups: dict[str, list[EvaluatedMatchup]] = {}
        for entry in evaluations:
            round_groups.setdefault((entry.round_number, entry.round_label), []).append(entry)
            seed_gap_groups.setdefault(entry.seed_gap_bucket, []).append(entry)

        overall_bias = self._shrunken_bias(overall_errors) * readiness
        round_biases = {
            round_number: (
                self._shrunken_bias(
                    [
                        game.favorite_outcome - game.favorite_win_probability
                        for game in group
                    ]
                )
                * readiness
                * self._sample_readiness(
                    len(group),
                    MIN_BUCKET_CALIBRATION_EVALUATIONS,
                )
            )
            for (round_number, _label), group in round_groups.items()
        }
        seed_gap_biases = {
            bucket: (
                self._shrunken_bias(
                    [
                        game.favorite_outcome - game.favorite_win_probability
                        for game in group
                    ]
                )
                * readiness
                * self._sample_readiness(
                    len(group),
                    MIN_BUCKET_CALIBRATION_EVALUATIONS,
                )
            )
            for bucket, group in seed_gap_groups.items()
        }

        round_metrics = [
            {
                "round_number": round_number,
                "round_label": label,
                "games": len(group),
                "pick_accuracy": round(
                    sum(1 for game in group if game.predicted_winner_correct) / len(group),
                    4,
                ),
                "average_brier": round(
                    sum(
                        (game.favorite_win_probability - game.favorite_outcome) ** 2
                        for game in group
                    ) / len(group),
                    4,
                ),
                "favorite_win_rate": round(
                    sum(game.favorite_outcome for game in group) / len(group),
                    4,
                ),
                "favorite_expectation": round(
                    sum(game.favorite_win_probability for game in group) / len(group),
                    4,
                ),
                "calibration_bias": round(round_biases.get(round_number, 0.0), 4),
            }
            for (round_number, label), group in sorted(round_groups.items())
        ]
        seed_gap_metrics = [
            {
                "bucket": bucket,
                "games": len(group),
                "pick_accuracy": round(
                    sum(1 for game in group if game.predicted_winner_correct) / len(group),
                    4,
                ),
                "favorite_win_rate": round(
                    sum(game.favorite_outcome for game in group) / len(group),
                    4,
                ),
                "favorite_expectation": round(
                    sum(game.favorite_win_probability for game in group) / len(group),
                    4,
                ),
                "calibration_bias": round(seed_gap_biases.get(bucket, 0.0), 4),
            }
            for bucket, group in sorted(seed_gap_groups.items())
        ]

        return {
            "evaluated_games": len(evaluations),
            "correct_picks": correct_picks,
            "pick_accuracy": correct_picks / len(evaluations),
            "average_brier": average_brier,
            "average_log_loss": average_log_loss,
            "favorite_win_rate": (
                sum(entry.favorite_outcome for entry in evaluations) / len(evaluations)
            ),
            "overall_bias": overall_bias,
            "round_biases": round_biases,
            "seed_gap_biases": seed_gap_biases,
            "round_metrics": round_metrics,
            "seed_gap_metrics": seed_gap_metrics,
            "readiness": readiness,
            "calibration_ready": len(evaluations) >= MIN_CALIBRATION_EVALUATIONS,
        }

    def _evaluate_completed_games(self, context: TournamentContext) -> list[EvaluatedMatchup]:
        evaluations: list[EvaluatedMatchup] = []
        for game in context.games:
            slots = sorted(
                context.teams_by_bracket.get(int(game["bracket_id"]), []),
                key=lambda row: int(row["slot_number"]),
            )
            if len(slots) < 2:
                continue

            locked_winner, _locked_summary = self._locked_result(game, slots)
            if locked_winner is None:
                continue

            round_number = int(game["round_number"])
            team_a = self._team_from_slot(
                slots[0],
                self._clean_region(game.get("region_title")),
                round_number,
                context.stats_by_team_id,
                context.stats_by_name,
                context.lineup_features_by_team_id,
                context.official_results_by_team,
            )
            team_b = self._team_from_slot(
                slots[1],
                self._clean_region(game.get("region_title")),
                round_number,
                context.stats_by_team_id,
                context.stats_by_name,
                context.lineup_features_by_team_id,
                context.official_results_by_team,
            )
            team_a_win = self._team_a_win_probability_raw(team_a, team_b)
            favorite_team = team_a if team_a_win >= 0.5 else team_b
            favorite_probability = max(team_a_win, 1 - team_a_win)
            evaluations.append(
                EvaluatedMatchup(
                    round_number=round_number,
                    round_label=str(game["round_title"]),
                    seed_gap_bucket=self._seed_gap_bucket(
                        abs(int(team_a["seed"]) - int(team_b["seed"]))
                    ),
                    favorite_win_probability=favorite_probability,
                    favorite_outcome=1.0 if favorite_team["name"] == locked_winner else 0.0,
                    favorite_won=favorite_team["name"] == locked_winner,
                    predicted_winner_correct=favorite_team["name"] == locked_winner,
                )
            )
        return evaluations

    def _shrunken_bias(self, errors: list[float]) -> float:
        if not errors:
            return 0.0
        mean_error = sum(errors) / len(errors)
        shrink = len(errors) / (len(errors) + 6)
        return mean_error * shrink

    def _seed_gap_bucket(self, seed_gap: int) -> str:
        if seed_gap <= 1:
            return "tight"
        if seed_gap <= 4:
            return "lean"
        if seed_gap <= 8:
            return "clear"
        return "heavy"

    def _resolve_season(self) -> int | None:
        if self.season is not None:
            return self.season
        if self.store is None:
            return None
        tournaments = self.store.list_tournaments()
        if not tournaments:
            return None
        return int(tournaments[0]["season"])

    def _team_from_slot(
        self,
        slot: dict[str, Any],
        region: str | None,
        current_round_number: int,
        stats_by_team_id: dict[int, dict[str, Any]],
        stats_by_name: dict[str, dict[str, Any]],
        lineup_features_by_team_id: dict[int, dict[str, Any]],
        official_results_by_team: dict[str, list[OfficialTournamentResult]],
    ) -> dict[str, Any]:
        name = str(slot.get("display_name") or slot.get("short_name") or "TBD")
        seed = int(slot.get("seed") or 16)
        team_id = int(slot["team_id"]) if slot.get("team_id") is not None else None
        return self._team_from_identity(
            name=name,
            seed=seed,
            region=region or "National",
            current_round_number=current_round_number,
            stats_by_team_id=stats_by_team_id,
            stats_by_name=stats_by_name,
            lineup_features_by_team_id=lineup_features_by_team_id,
            official_results_by_team=official_results_by_team,
            team_id=team_id,
        )

    def _team_from_identity(
        self,
        name: str,
        seed: int,
        region: str,
        current_round_number: int,
        stats_by_team_id: dict[int, dict[str, Any]],
        stats_by_name: dict[str, dict[str, Any]],
        lineup_features_by_team_id: dict[int, dict[str, Any]],
        official_results_by_team: dict[str, list[OfficialTournamentResult]],
        team_id: int | None = None,
    ) -> dict[str, Any]:
        stats_row = None
        if team_id is not None:
            stats_row = stats_by_team_id.get(team_id)
        if stats_row is None:
            stats_row = stats_by_name.get(self._normalize_name(name))

        resolved_seed = int(seed or (stats_row.get("seed") if stats_row else 16) or 16)
        base_profile = (
            self._profile_from_stats(seed=resolved_seed, stats_row=stats_row)
            if stats_row is not None
            else self._fallback_profile(name=name, seed=resolved_seed)
        )
        lineup_profile, lineup_context = self._apply_lineup_context(
            team_id=team_id,
            base_profile=base_profile,
            lineup_features_by_team_id=lineup_features_by_team_id,
        )
        adjusted_profile = self._apply_tournament_form(
            team_name=name,
            team_id=team_id,
            seed=resolved_seed,
            current_round_number=current_round_number,
            base_profile=lineup_profile,
            stats_by_team_id=stats_by_team_id,
            stats_by_name=stats_by_name,
            official_results_by_team=official_results_by_team,
        )
        official_results = self._team_official_results(
            team_name=name,
            team_id=team_id,
            current_round_number=current_round_number,
            official_results_by_team=official_results_by_team,
        )
        profile_delta = adjusted_profile.rating - lineup_profile.rating
        return {
            "name": name,
            "team_id": team_id,
            "seed": resolved_seed,
            "region": region,
            "profile": {
                "rating": round(adjusted_profile.rating, 1),
                "offense": round(adjusted_profile.offense, 1),
                "defense": round(adjusted_profile.defense, 1),
                "tempo": round(adjusted_profile.tempo, 1),
                "experience": adjusted_profile.experience,
            },
            "tournament_form": {
                "official_wins": len(official_results),
                "rating_delta": round(profile_delta, 2),
            },
            "lineup_context": lineup_context,
        }

    def _project_matchup(
        self,
        matchup_id: str,
        round_number: int,
        round_label: str,
        region: str,
        team_a: dict[str, Any],
        team_b: dict[str, Any],
        locked_winner: str | None = None,
        locked_summary: str | None = None,
        state: MatchupState | None = None,
        prediction_result: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        team_a_win, calibration_note = self._team_a_win_probability(
            team_a,
            team_b,
            round_number=round_number,
        )
        projected_winner = team_a if team_a_win >= 0.5 else team_b
        projected_probability = (
            team_a_win if projected_winner["name"] == team_a["name"] else 1 - team_a_win
        )
        simulated_win_pct = self._simulate_matchup(
            matchup_id=matchup_id,
            team_a=team_a,
            team_b=team_b,
            team_a_win=team_a_win,
            predicted_winner=projected_winner,
        )

        if locked_winner is not None:
            projected_winner = team_a if team_a["name"] == locked_winner else team_b
            projected_probability = 1.0
            simulated_win_pct = 1.0

        explanation = self._build_explanation(
            team_a=team_a,
            team_b=team_b,
            predicted_winner=projected_winner,
            win_probability=projected_probability,
            locked_summary=locked_summary,
            calibration_note=calibration_note,
            prediction_result=prediction_result,
        )
        matchup_state = state or MatchupState(
            status="scheduled",
            label=round_label,
            is_official=False,
        )
        return {
            "id": matchup_id,
            "round_number": round_number - 1,
            "round_label": round_label,
            "region": region,
            "team_a": team_a,
            "team_b": team_b,
            "predicted_winner": projected_winner,
            "win_probability": round(projected_probability, 4),
            "simulated_win_pct": round(simulated_win_pct, 4),
            "state": {
                "status": matchup_state.status,
                "label": matchup_state.label,
                "is_official": matchup_state.is_official,
                "team_a_score": matchup_state.team_a_score,
                "team_b_score": matchup_state.team_b_score,
                "current_period": matchup_state.current_period,
                "contest_clock": matchup_state.contest_clock,
            },
            "explanation": explanation,
            "prediction_result": prediction_result,
        }

    def _team_a_win_probability_raw(self, team_a: dict[str, Any], team_b: dict[str, Any]) -> float:
        profile_a = team_a["profile"]
        profile_b = team_b["profile"]
        rating_gap = profile_a["rating"] - profile_b["rating"]
        offense_gap = profile_a["offense"] - profile_b["defense"]
        defense_gap = profile_a["defense"] - profile_b["offense"]
        seed_gap = team_b["seed"] - team_a["seed"]
        experience_gap = profile_a["experience"] - profile_b["experience"]
        weights = (
            self._model_tuning["weights"]
            if self._model_tuning is not None
            else DEFAULT_MODEL_WEIGHTS
        )
        edge = (
            rating_gap * weights["rating"]
            + offense_gap * weights["offense"]
            + defense_gap * weights["defense"]
            + seed_gap * weights["seed"]
            + experience_gap * weights["experience"]
        )
        probability = 1.0 / (1.0 + math.exp(-(edge / 7.2)))
        return min(0.97, max(0.03, probability))

    def _team_a_win_probability(
        self,
        team_a: dict[str, Any],
        team_b: dict[str, Any],
        *,
        round_number: int,
    ) -> tuple[float, str | None]:
        base_probability = self._team_a_win_probability_raw(team_a, team_b)
        calibration = self._calibrate_probability(
            probability=base_probability,
            round_number=round_number,
            team_a=team_a,
            team_b=team_b,
        )
        return calibration

    def _calibrate_probability(
        self,
        *,
        probability: float,
        round_number: int,
        team_a: dict[str, Any],
        team_b: dict[str, Any],
    ) -> tuple[float, str | None]:
        if self._calibration_model is None:
            return probability, None
        if not bool(self._calibration_model.get("calibration_ready")):
            return probability, None

        favorite_is_team_a = probability >= 0.5
        favorite_probability = probability if favorite_is_team_a else 1 - probability
        seed_gap = abs(int(team_a["seed"]) - int(team_b["seed"]))
        seed_bucket = self._seed_gap_bucket(seed_gap)
        overall_bias = float(self._calibration_model["overall_bias"])
        round_bias = float(self._calibration_model["round_biases"].get(round_number, 0.0))
        seed_bias = float(self._calibration_model["seed_gap_biases"].get(seed_bucket, 0.0))
        delta = max(
            -0.12,
            min(
                0.12,
                (overall_bias * 0.35) + (round_bias * 0.9) + (seed_bias * 0.65),
            ),
        )
        if abs(delta) < 0.0025:
            return probability, None

        calibrated_favorite = min(0.97, max(0.03, favorite_probability + delta))
        calibrated_probability = (
            calibrated_favorite if favorite_is_team_a else 1 - calibrated_favorite
        )
        direction = "up" if delta > 0 else "down"
        note = (
            f"Calibration check: {self._calibration_model['evaluated_games']} "
            "finished official game(s) "
            f"shift this round's favorite track {direction} {abs(delta) * 100:.1f} point(s)."
        )
        return calibrated_probability, note

    def _simulate_matchup(
        self,
        matchup_id: str,
        team_a: dict[str, Any],
        team_b: dict[str, Any],
        team_a_win: float,
        predicted_winner: dict[str, Any],
    ) -> float:
        rng = random.Random(f"{matchup_id}:{self.simulations}:{team_a['name']}:{team_b['name']}")
        team_a_wins = 0
        for _ in range(self.simulations):
            if rng.random() < team_a_win:
                team_a_wins += 1
        if predicted_winner["name"] == team_a["name"]:
            return team_a_wins / self.simulations
        return 1 - (team_a_wins / self.simulations)

    def _locked_result(
        self,
        game: dict[str, Any],
        slots: list[dict[str, Any]],
    ) -> tuple[str | None, str | None]:
        for slot in slots:
            if slot.get("is_winner"):
                return self._slot_name(slot), self._slot_score_summary(slots)

        status = self._normalize_name(str(game.get("status_code_display") or ""))
        if status in {"final", "post", "complete"}:
            scored = [slot for slot in slots if slot.get("score") is not None]
            if len(scored) == 2 and int(scored[0]["score"]) != int(scored[1]["score"]):
                winner = max(scored, key=lambda row: int(row["score"]))
                return self._slot_name(winner), self._slot_score_summary(slots)

        return None, None

    def _matchup_state(
        self,
        game: dict[str, Any],
        slots: list[dict[str, Any]],
        locked_winner: str | None,
    ) -> MatchupState:
        normalized_status = self._normalize_name(
            str(
                game.get("status_code_display")
                or game.get("gamestate_display")
                or game.get("game_state")
                or ""
            )
        )
        team_a_score = self._score_from_slot(slots, 0)
        team_b_score = self._score_from_slot(slots, 1)
        current_period = game.get("current_period")
        contest_clock = game.get("contest_clock")

        if locked_winner is not None or normalized_status in {"final", "post", "complete"}:
            return MatchupState(
                status="final",
                label="Final",
                is_official=locked_winner is not None,
                team_a_score=team_a_score,
                team_b_score=team_b_score,
                current_period=current_period,
                contest_clock=contest_clock,
            )

        if normalized_status.startswith("pre") or normalized_status in {"scheduled", "upcoming"}:
            return MatchupState(
                status="scheduled",
                label=str(game.get("round_title") or "Scheduled"),
                is_official=False,
                team_a_score=team_a_score,
                team_b_score=team_b_score,
                current_period=current_period,
                contest_clock=contest_clock,
            )

        live_label = str(game.get("gamestate_display") or "Live").strip() or "Live"
        return MatchupState(
            status="live",
            label=live_label,
            is_official=False,
            team_a_score=team_a_score,
            team_b_score=team_b_score,
            current_period=current_period,
            contest_clock=contest_clock,
        )

    def _slot_score_summary(self, slots: list[dict[str, Any]]) -> str | None:
        scored = [slot for slot in slots if slot.get("score") is not None]
        if len(scored) != 2:
            return None
        ordered = sorted(scored, key=lambda row: int(row["slot_number"]))
        return (
            f"Official NCAA result: {self._slot_name(ordered[0])} {int(ordered[0]['score'])}, "
            f"{self._slot_name(ordered[1])} {int(ordered[1]['score'])}."
        )

    def _slot_name(self, slot: dict[str, Any]) -> str:
        return str(slot.get("display_name") or slot.get("short_name") or "TBD")

    def _score_from_slot(self, slots: list[dict[str, Any]], index: int) -> int | None:
        if len(slots) <= index:
            return None
        score = slots[index].get("score")
        if score in (None, ""):
            return None
        try:
            return int(score)
        except (TypeError, ValueError):
            return None

    def _profile_from_stats(self, seed: int, stats_row: dict[str, Any]) -> TeamProfile:
        values = self._decode_values(stats_row.get("values_json"))
        offense = self._to_float(values.get("overall_efficiency"), 111.0)
        opponent_efficiency = self._to_float(values.get("opponent_efficiency"), 101.0)
        defense = max(82.0, 200.0 - opponent_efficiency)
        awp = self._to_float(stats_row.get("awp"), 0.65)
        sos = self._to_float(stats_row.get("sos"), 0.5)
        rebounds = self._to_float(values.get("overall_rebounds_per_game"), 34.0)
        fastbreak = self._to_float(values.get("overall_fastbreak_pts"), 8.0)
        recent = self._recent_form_bucket(values)
        tempo = 64.0 + min(10.0, fastbreak / 2.1) + max(0.0, (rebounds - 32.0) / 5.0)
        rating = (
            62.0
            + ((offense - opponent_efficiency) * 1.18)
            + (awp * 18.0)
            + (sos * 4.0)
            + (recent * 5.5)
            - (seed * 0.2)
        )
        return TeamProfile(
            rating=rating,
            offense=offense,
            defense=defense,
            tempo=tempo,
            experience=recent,
        )

    def _apply_lineup_context(
        self,
        *,
        team_id: int | None,
        base_profile: TeamProfile,
        lineup_features_by_team_id: dict[int, dict[str, Any]],
    ) -> tuple[TeamProfile, dict[str, Any]]:
        if team_id is None:
            return base_profile, {}
        lineup = lineup_features_by_team_id.get(team_id)
        if not lineup:
            return base_profile, {}

        rating_delta = self._to_float(lineup.get("rating_delta"), 0.0)
        offense_delta = self._to_float(lineup.get("offense_delta"), 0.0)
        defense_delta = self._to_float(lineup.get("defense_delta"), 0.0)
        tempo_delta = self._to_float(lineup.get("tempo_delta"), 0.0)
        experience_delta = int(lineup.get("experience_delta") or 0)
        adjusted = TeamProfile(
            rating=base_profile.rating + rating_delta,
            offense=max(90.0, base_profile.offense + offense_delta),
            defense=max(80.0, base_profile.defense + defense_delta),
            tempo=max(58.0, base_profile.tempo + tempo_delta),
            experience=max(1, min(5, base_profile.experience + experience_delta)),
        )
        return adjusted, {
            "roster_size": int(lineup.get("roster_size") or 0),
            "available_players": int(lineup.get("available_players") or 0),
            "unavailable_players": int(lineup.get("unavailable_players") or 0),
            "limited_players": int(lineup.get("limited_players") or 0),
            "signal_mode": str(lineup.get("signal_mode") or "neutral"),
            "signal_confidence": round(self._to_float(lineup.get("signal_confidence"), 0.0), 2),
            "official_signal_count": int(lineup.get("official_signal_count") or 0),
            "inferred_signal_count": int(lineup.get("inferred_signal_count") or 0),
            "official_unavailable_players": int(lineup.get("official_unavailable_players") or 0),
            "official_limited_players": int(lineup.get("official_limited_players") or 0),
            "inferred_unavailable_players": int(lineup.get("inferred_unavailable_players") or 0),
            "inferred_limited_players": int(lineup.get("inferred_limited_players") or 0),
            "rating_delta": round(rating_delta, 2),
            "offense_delta": round(offense_delta, 2),
            "defense_delta": round(defense_delta, 2),
            "tempo_delta": round(tempo_delta, 2),
        }

    def _fallback_profile(self, name: str, seed: int) -> TeamProfile:
        base = sum(ord(char) for char in name)
        rating = 70.0 + ((100 - min(seed, 16) * 4) * 0.45) + (base % 11)
        offense = 104.0 + (base % 13)
        defense = 96.0 + ((base // 3) % 11)
        tempo = 64.0 + ((base // 5) % 7)
        experience = 2 + (base % 4)
        return TeamProfile(
            rating=rating,
            offense=offense,
            defense=defense,
            tempo=tempo,
            experience=experience,
        )

    def _recent_form_bucket(self, values: dict[str, Any]) -> int:
        record = (
            values.get("last_ten_games_record")
            or values.get("last_ten_games")
            or values.get("last_ten_games_label")
        )
        if not record:
            return 3
        wins_text = str(record).split("-")[0].strip()
        try:
            wins = int(wins_text)
        except ValueError:
            return 3
        return max(1, min(5, round((wins / 10) * 5)))

    def _build_explanation(
        self,
        team_a: dict[str, Any],
        team_b: dict[str, Any],
        predicted_winner: dict[str, Any],
        win_probability: float,
        locked_summary: str | None,
        calibration_note: str | None = None,
        prediction_result: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        loser = team_b if predicted_winner["name"] == team_a["name"] else team_a
        winner_profile = predicted_winner["profile"]
        loser_profile = loser["profile"]
        rating_edge = winner_profile["rating"] - loser_profile["rating"]
        offense_edge = winner_profile["offense"] - loser_profile["defense"]
        seed_edge = loser["seed"] - predicted_winner["seed"]

        if locked_summary is not None:
            summary = f"{predicted_winner['name']} is locked in from the official NCAA result."
            factors = [
                locked_summary,
                (
                    f"{predicted_winner['name']} already advanced, "
                    "so the dashboard preserves the official outcome."
                ),
                "Future simulated rounds now build on this confirmed result.",
            ]
            if prediction_result is not None:
                predicted_name = prediction_result["predicted_winner_name"]
                official_name = (
                    prediction_result.get("official_winner_name") or predicted_winner["name"]
                )
                was_correct = prediction_result.get("was_correct")
                if was_correct is True:
                    factors.insert(
                        1,
                        (
                            f"Saved pregame pick: {predicted_name}. "
                            f"It matched the official winner {official_name}."
                        ),
                    )
                elif was_correct is False:
                    factors.insert(
                        1,
                        (
                            f"Saved pregame pick: {predicted_name}. "
                            f"It missed once {official_name} officially advanced."
                        ),
                    )
            return {"summary": summary, "factors": factors}

        summary = (
            f"{predicted_winner['name']} projects forward with a {win_probability * 100:.1f}% "
            f"edge in this matchup."
        )
        factors = [
            f"Rating edge: {rating_edge:+.1f} points in the model profile.",
            (
                f"Offense vs. defense shape: {offense_edge:+.1f} when the winner's offense "
                "meets the opponent's defense."
            ),
            f"Seed pressure: {seed_edge:+d} seed-line advantage for {predicted_winner['name']}.",
            (
                f"Recent-readiness bucket: {winner_profile['experience']} "
                f"vs {loser_profile['experience']} "
                "from official recent-form signals."
            ),
        ]
        winner_form = predicted_winner.get("tournament_form", {})
        loser_form = loser.get("tournament_form", {})
        winner_lineup = predicted_winner.get("lineup_context", {})
        loser_lineup = loser.get("lineup_context", {})
        if winner_form.get("official_wins", 0) or loser_form.get("official_wins", 0):
            factors.append(
                (
                    f"Tournament form: {predicted_winner['name']} carries "
                    f"{winner_form.get('official_wins', 0)} official win(s) and a "
                    f"{winner_form.get('rating_delta', 0.0):+.1f} live rating adjustment "
                    "from completed games."
                )
            )
        if (
            winner_lineup.get("unavailable_players", 0)
            or winner_lineup.get("limited_players", 0)
            or loser_lineup.get("unavailable_players", 0)
            or loser_lineup.get("limited_players", 0)
        ):
            winner_signal_copy = self._lineup_signal_copy(
                predicted_winner["name"],
                winner_lineup,
            )
            loser_signal_copy = self._lineup_signal_copy(loser["name"], loser_lineup)
            factors.append(
                (
                    f"Lineup signal: {winner_signal_copy} "
                    f"{loser_signal_copy} "
                    "These lineup effects are inferred from public participation trends and "
                    "recent box-score usage unless marked official."
                )
            )
        if calibration_note is not None:
            factors.append(calibration_note)
        return {"summary": summary, "factors": factors}

    def _lineup_signal_copy(self, team_name: str, lineup: dict[str, Any]) -> str:
        mode = str(lineup.get("signal_mode") or "neutral")
        confidence = self._to_float(lineup.get("signal_confidence"), 0.0)
        unavailable = int(lineup.get("unavailable_players") or 0)
        limited = int(lineup.get("limited_players") or 0)
        official_count = int(lineup.get("official_signal_count") or 0)
        inferred_count = int(lineup.get("inferred_signal_count") or 0)
        if mode == "official":
            source_label = "official championship reporting"
        elif mode == "mixed":
            source_label = "mixed official and inferred reporting"
        elif mode == "inferred":
            source_label = "inferred public participation data"
        else:
            source_label = "no actionable public lineup signal"
        return (
            f"{team_name} carries {unavailable} unavailable and {limited} limited player(s) "
            f"on a {confidence:.2f} confidence {source_label} read "
            f"({official_count} official, {inferred_count} inferred signal(s))."
        )

    def _build_legacy_bracket(self) -> dict[str, Any]:
        self._simulation_settings = self._default_simulation_settings()
        regions: list[dict[str, Any]] = []
        final_four_candidates: list[dict[str, Any]] = []

        for region_name in REGION_ORDER:
            opening_round = [
                self._project_matchup(
                    matchup_id=f"legacy-{region_name.lower()}-{index + 1}",
                    round_number=2,
                    round_label="First Round",
                    region=region_name.title(),
                    team_a=self._legacy_team(team_a_name, team_a_seed, region_name.title()),
                    team_b=self._legacy_team(team_b_name, team_b_seed, region_name.title()),
                )
                for index, (team_a_name, team_a_seed, team_b_name, team_b_seed) in enumerate(
                    LEGACY_FIRST_ROUND[region_name]
                )
            ]
            second_round = self._advance_round(
                round_label="Second Round",
                region=region_name.title(),
                round_number=3,
                matchups=opening_round,
            )
            elite_eight = self._advance_round(
                round_label="Elite Eight",
                region=region_name.title(),
                round_number=5,
                matchups=second_round,
            )
            regions.append(
                {
                    "name": region_name.title(),
                    "rounds": [
                        {"slug": "first-round", "label": "First Round", "matchups": opening_round},
                        {"slug": "second-round", "label": "Second Round", "matchups": second_round},
                        {"slug": "elite-eight", "label": "Elite Eight", "matchups": elite_eight},
                    ],
                }
            )
            final_four_candidates.extend(matchup["predicted_winner"] for matchup in elite_eight)

        final_four_matchups = self._pair_teams(
            teams=final_four_candidates,
            region="National",
            round_label="Final Four",
            round_number=6,
            matchup_prefix="legacy-final-four",
        )
        championship = self._advance_round(
            round_label="Championship",
            region="National",
            round_number=7,
            matchups=final_four_matchups,
        )
        return {
            "simulations": self.simulations,
            "simulation_settings": self._simulation_settings,
            "regions": regions,
            "finals": [
                {"slug": "final-four", "label": "Final Four", "matchups": final_four_matchups},
                {"slug": "championship", "label": "Championship", "matchups": championship},
            ],
        }

    def _advance_round(
        self,
        round_label: str,
        region: str,
        round_number: int,
        matchups: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        teams = [matchup["predicted_winner"] for matchup in matchups]
        return self._pair_teams(
            teams=teams,
            region=region,
            round_label=round_label,
            round_number=round_number,
            matchup_prefix=f"legacy-{self._normalize_name(region)}-{self._normalize_name(round_label)}",
        )

    def _pair_teams(
        self,
        teams: list[dict[str, Any]],
        region: str,
        round_label: str,
        round_number: int,
        matchup_prefix: str,
    ) -> list[dict[str, Any]]:
        pairings: list[dict[str, Any]] = []
        for index in range(0, len(teams), 2):
            if index + 1 >= len(teams):
                break
            pairings.append(
                self._project_matchup(
                    matchup_id=f"{matchup_prefix}-{(index // 2) + 1}",
                    round_number=round_number,
                    round_label=round_label,
                    region=region,
                    team_a=teams[index],
                    team_b=teams[index + 1],
                )
            )
        return pairings

    def _legacy_team(self, name: str, seed: int, region: str) -> dict[str, Any]:
        profile = self._fallback_profile(name=name, seed=seed)
        return {
            "name": name,
            "seed": seed,
            "region": region,
            "profile": {
                "rating": round(profile.rating, 1),
                "offense": round(profile.offense, 1),
                "defense": round(profile.defense, 1),
                "tempo": round(profile.tempo, 1),
                "experience": profile.experience,
            },
        }

    def _decode_values(self, raw_values: Any) -> dict[str, Any]:
        if isinstance(raw_values, dict):
            return raw_values
        if not raw_values:
            return {}
        try:
            decoded = json.loads(str(raw_values))
        except json.JSONDecodeError:
            return {}
        return decoded if isinstance(decoded, dict) else {}

    def _to_float(self, value: Any, default: float) -> float:
        if value in (None, ""):
            return default
        try:
            return float(value)
        except (TypeError, ValueError):
            return default

    def _clean_region(self, value: Any) -> str | None:
        if value is None:
            return None
        cleaned = " ".join(str(value).split()).upper()
        return cleaned or None

    def _normalize_name(self, value: str) -> str:
        return "".join(char.lower() for char in value if char.isalnum())

    def _victor_position_sort(self, value: Any) -> int:
        normalized = self._normalize_name(str(value or ""))
        if normalized in {"top", "upper"}:
            return 0
        if normalized in {"bottom", "lower"}:
            return 1
        return 2

    def _official_results_by_team(
        self,
        games: list[dict[str, Any]],
        teams_by_bracket: dict[int, list[dict[str, Any]]],
    ) -> dict[str, list[OfficialTournamentResult]]:
        results: dict[str, list[OfficialTournamentResult]] = {}
        for game in games:
            slots = sorted(
                teams_by_bracket.get(int(game["bracket_id"]), []),
                key=lambda row: int(row["slot_number"]),
            )
            if len(slots) < 2:
                continue

            winner_slot: dict[str, Any] | None = next(
                (slot for slot in slots if slot.get("is_winner")),
                None,
            )
            if winner_slot is None:
                status = self._normalize_name(str(game.get("status_code_display") or ""))
                if status not in {"final", "post", "complete"}:
                    continue
                scored_slots = [slot for slot in slots if slot.get("score") not in (None, "")]
                if len(scored_slots) != 2:
                    continue
                if int(scored_slots[0]["score"]) == int(scored_slots[1]["score"]):
                    continue
                winner_slot = max(scored_slots, key=lambda row: int(row["score"]))

            loser_slot = next((slot for slot in slots if slot is not winner_slot), None)
            if loser_slot is None:
                continue

            team_score = self._slot_score_value(winner_slot)
            opponent_score = self._slot_score_value(loser_slot)
            if team_score is None or opponent_score is None:
                continue

            record = OfficialTournamentResult(
                round_number=int(game["round_number"]),
                opponent_name=self._slot_name(loser_slot),
                opponent_seed=int(loser_slot.get("seed") or 16),
                opponent_team_id=(
                    int(loser_slot["team_id"])
                    if loser_slot.get("team_id") is not None
                    else None
                ),
                team_score=team_score,
                opponent_score=opponent_score,
            )
            for key in self._team_lookup_keys(
                self._slot_name(winner_slot),
                winner_slot.get("team_id"),
            ):
                results.setdefault(key, []).append(record)

        for entries in results.values():
            entries.sort(key=lambda row: row.round_number)
        return results

    def _team_lookup_keys(self, name: str, team_id: Any) -> list[str]:
        keys = [f"name:{self._normalize_name(name)}"]
        if team_id not in (None, ""):
            keys.insert(0, f"id:{int(team_id)}")
        return keys

    def _team_official_results(
        self,
        team_name: str,
        team_id: int | None,
        current_round_number: int,
        official_results_by_team: dict[str, list[OfficialTournamentResult]],
    ) -> list[OfficialTournamentResult]:
        deduped: dict[tuple[Any, ...], OfficialTournamentResult] = {}
        for key in self._team_lookup_keys(team_name, team_id):
            for result in official_results_by_team.get(key, []):
                if result.round_number >= current_round_number:
                    continue
                signature = (
                    result.round_number,
                    result.opponent_name,
                    result.team_score,
                    result.opponent_score,
                )
                deduped[signature] = result
        return [deduped[key] for key in sorted(deduped)]

    def _apply_tournament_form(
        self,
        team_name: str,
        team_id: int | None,
        seed: int,
        current_round_number: int,
        base_profile: TeamProfile,
        stats_by_team_id: dict[int, dict[str, Any]],
        stats_by_name: dict[str, dict[str, Any]],
        official_results_by_team: dict[str, list[OfficialTournamentResult]],
    ) -> TeamProfile:
        results = self._team_official_results(
            team_name=team_name,
            team_id=team_id,
            current_round_number=current_round_number,
            official_results_by_team=official_results_by_team,
        )
        if not results:
            return base_profile

        adjusted = base_profile
        for result in results:
            opponent_stats = None
            if result.opponent_team_id is not None:
                opponent_stats = stats_by_team_id.get(result.opponent_team_id)
            if opponent_stats is None:
                opponent_stats = stats_by_name.get(self._normalize_name(result.opponent_name))
            opponent_profile = (
                self._profile_from_stats(seed=result.opponent_seed, stats_row=opponent_stats)
                if opponent_stats is not None
                else self._fallback_profile(name=result.opponent_name, seed=result.opponent_seed)
            )

            expected = self._team_a_win_probability_raw(
                team_a={
                    "name": team_name,
                    "seed": seed,
                    "profile": {
                        "rating": adjusted.rating,
                        "offense": adjusted.offense,
                        "defense": adjusted.defense,
                        "tempo": adjusted.tempo,
                        "experience": adjusted.experience,
                    },
                },
                team_b={
                    "name": result.opponent_name,
                    "seed": result.opponent_seed,
                    "profile": {
                        "rating": opponent_profile.rating,
                        "offense": opponent_profile.offense,
                        "defense": opponent_profile.defense,
                        "tempo": opponent_profile.tempo,
                        "experience": opponent_profile.experience,
                    },
                },
            )
            margin = result.team_score - result.opponent_score
            surprise_delta = (1.0 - expected) * 4.8
            margin_delta = max(-0.45, min(0.65, (margin - 6.0) / 18.0)) * 2.2
            rating_delta = max(-1.0, min(3.2, surprise_delta + margin_delta))
            offense_delta = max(
                -1.3,
                min(1.8, (result.team_score - opponent_profile.defense) / 12.0),
            )
            defense_delta = max(
                -1.3,
                min(1.8, (opponent_profile.offense - result.opponent_score) / 12.0),
            )
            adjusted = TeamProfile(
                rating=adjusted.rating + rating_delta,
                offense=adjusted.offense + offense_delta,
                defense=adjusted.defense + defense_delta,
                tempo=adjusted.tempo,
                experience=min(5, max(adjusted.experience, base_profile.experience + 1)),
            )

        return adjusted

    def _slot_score_value(self, slot: dict[str, Any]) -> int | None:
        score = slot.get("score")
        if score in (None, ""):
            return None
        try:
            return int(score)
        except (TypeError, ValueError):
            return None
