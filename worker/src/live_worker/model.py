"""The bracket model.

Every constant is written down here, and nothing is fitted to the same games it
scores. The model is deliberately small: efficiency margin, schedule strength,
recent form, and one seed prior.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

from .contract import PredictedGame

MODEL_VERSION = "bracket-v5"

# Logit scale. Larger means a flatter curve.
LOGIT_SCALE = 9.0
# Weight on the seed gap. Seed is used here only, never inside team strength.
SEED_WEIGHT = 0.12
# Schedule strength is a 0..1 value; this is the points of margin per unit.
SOS_WEIGHT = 12.0
# One win above .500 in the last ten is worth this many points of margin.
FORM_WEIGHT = 1.2
# Keep probabilities away from certainty.
MIN_PROBABILITY = 0.03
MAX_PROBABILITY = 0.97


@dataclass(slots=True)
class Strength:
    value: float
    efficiency: float
    sos: float
    form: int

    @property
    def has_stats(self) -> bool:
        return not math.isnan(self.efficiency)


def _number(value: Any, fallback: float = float("nan")) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return fallback


def _recent_form(values: dict[str, Any]) -> int:
    record = values.get("last_ten_games_record") or values.get("last_ten_games")
    if not record:
        return 0
    wins = str(record).split("-", 1)[0].strip()
    try:
        return max(-5, min(5, int(wins) - 5))
    except ValueError:
        return 0


def strength_from_stats(values: dict[str, Any]) -> Strength:
    offense = _number(values.get("overall_efficiency"))
    defense = _number(values.get("opponent_efficiency"))
    if math.isnan(offense) or math.isnan(defense):
        return Strength(value=float("nan"), efficiency=float("nan"), sos=0.0, form=0)

    sos = _number(values.get("sos"), 0.5)
    form = _recent_form(values)
    efficiency = offense - defense
    value = efficiency + (sos - 0.5) * SOS_WEIGHT + form * FORM_WEIGHT
    return Strength(value=value, efficiency=efficiency, sos=sos, form=form)


def win_probability(team_a: Strength, team_b: Strength, seed_a: int, seed_b: int) -> float:
    edge = (team_a.value - team_b.value) + (seed_b - seed_a) * SEED_WEIGHT
    probability = 1.0 / (1.0 + math.exp(-edge / LOGIT_SCALE))
    return min(MAX_PROBABILITY, max(MIN_PROBABILITY, probability))


def factors(team_a: Strength, team_b: Strength, seed_a: int, seed_b: int) -> list[str]:
    out = [
        f"Efficiency margin {team_a.efficiency:+.1f} vs {team_b.efficiency:+.1f}",
        f"Schedule strength {team_a.sos:.2f} vs {team_b.sos:.2f}",
        f"Recent form {team_a.form:+d} vs {team_b.form:+d}",
        f"Seed {seed_a} vs {seed_b}",
    ]
    return out


@dataclass(slots=True)
class Side:
    team_id: int = 0
    name: str = ""
    seed: int = 16
    score: int = 0


@dataclass(slots=True)
class GameState:
    bracket_id: int
    next_bracket_id: int
    slot_in_next: int
    round_number: int
    round_label: str
    region: str
    status: str
    team_a: Side
    team_b: Side
    official_winner_team_id: int


def _side_from_row(row: dict[str, Any], prefix: str) -> Side:
    return Side(
        team_id=int(row.get(f"team_{prefix}_team_id") or 0),
        name=str(row.get(f"team_{prefix}_name") or ""),
        seed=int(row.get(f"team_{prefix}_seed") or 16),
        score=int(row.get(f"team_{prefix}_score") or 0),
    )


def games_from_rows(rows: list[dict[str, Any]]) -> list[GameState]:
    games: list[GameState] = []
    for row in rows:
        games.append(
            GameState(
                bracket_id=int(row["bracket_id"]),
                next_bracket_id=int(row.get("next_bracket_id") or 0),
                slot_in_next=int(row.get("slot_in_next") or 0),
                round_number=int(row.get("round_number") or 0),
                round_label=str(row.get("round_label") or ""),
                region=str(row.get("region") or ""),
                status=str(row.get("status") or "scheduled"),
                team_a=_side_from_row(row, "a"),
                team_b=_side_from_row(row, "b"),
                official_winner_team_id=int(row.get("official_winner_team_id") or 0),
            )
        )
    return games


def build_predictions(
    rows: list[dict[str, Any]],
    stats: dict[str, dict[str, Any]],
) -> tuple[list[PredictedGame], int]:
    """Walk the bracket once and project every game with two known teams.

    Returns the predictions and the number of games skipped for missing stats.
    """
    games = games_from_rows(rows)
    by_next: dict[int, list[GameState]] = {}
    for game in games:
        if game.next_bracket_id:
            by_next.setdefault(game.next_bracket_id, []).append(game)

    strengths: dict[str, Strength] = {}
    for name, values in stats.items():
        strengths[name] = strength_from_stats(values)

    predictions: list[PredictedGame] = []
    skipped = 0
    # bracket_id -> (side, official)
    advance: dict[int, Side] = {}

    for game in sorted(games, key=lambda g: (g.round_number, g.bracket_id)):
        team_a = game.team_a
        if not team_a.name:
            team_a = _feeder_side(by_next.get(game.bracket_id), 1, advance)
        team_b = game.team_b
        if not team_b.name:
            team_b = _feeder_side(by_next.get(game.bracket_id), 2, advance)
        if not team_a.name or not team_b.name:
            continue

        projected = not game.team_a.name or not game.team_b.name
        strength_a = strengths.get(team_a.name)
        strength_b = strengths.get(team_b.name)
        if (strength_a is None or strength_b is None) or not (
            strength_a.has_stats and strength_b.has_stats
        ):
            skipped += 1
            continue

        probability = win_probability(strength_a, strength_b, team_a.seed, team_b.seed)
        winner = team_a if probability >= 0.5 else team_b
        loser = team_b if winner is team_a else team_a
        winner_probability = probability if winner is team_a else 1.0 - probability

        summary = (
            f"{winner.name} projects ahead of {loser.name} "
            f"({winner_probability:.0%}) on efficiency margin and seed position."
        )

        predictions.append(
            PredictedGame(
                bracket_id=game.bracket_id,
                team_a_team_id=team_a.team_id,
                team_a_name=team_a.name,
                team_a_seed=team_a.seed,
                team_b_team_id=team_b.team_id,
                team_b_name=team_b.name,
                team_b_seed=team_b.seed,
                winner_team_id=winner.team_id,
                winner_name=winner.name,
                win_probability=round(winner_probability, 4),
                factors=factors(strength_a, strength_b, team_a.seed, team_b.seed),
                summary=summary,
                projected=projected,
            )
        )

        if game.status == "final" and game.official_winner_team_id:
            official = team_a if game.official_winner_team_id == team_a.team_id else team_b
            advance[game.bracket_id] = official
        else:
            advance[game.bracket_id] = winner

    return predictions, skipped


def _feeder_side(
    feeders: list[GameState] | None,
    slot: int,
    advance: dict[int, Side],
) -> Side:
    if not feeders:
        return Side()
    for feeder in feeders:
        if feeder.slot_in_next != slot:
            continue
        side = advance.get(feeder.bracket_id)
        if side is not None:
            return side
    return Side()
