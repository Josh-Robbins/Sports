from __future__ import annotations

from live_worker.model import (
    MAX_PROBABILITY,
    MIN_PROBABILITY,
    build_predictions,
    strength_from_stats,
    win_probability,
)


def game(
    bracket_id: int,
    round_number: int,
    team_a: str,
    team_b: str,
    seed_a: int = 1,
    seed_b: int = 16,
    next_bracket_id: int = 0,
    slot_in_next: int = 0,
    status: str = "scheduled",
    official_winner_team_id: int = 0,
) -> dict:
    return {
        "bracket_id": bracket_id,
        "next_bracket_id": next_bracket_id,
        "slot_in_next": slot_in_next,
        "round_number": round_number,
        "round_label": f"Round {round_number}",
        "region": "East",
        "status": status,
        "starts_at": "",
        "team_a_team_id": 100 + bracket_id * 2,
        "team_a_name": team_a,
        "team_a_seed": seed_a,
        "team_a_score": 0,
        "team_b_team_id": 100 + bracket_id * 2 + 1,
        "team_b_name": team_b,
        "team_b_seed": seed_b,
        "team_b_score": 0,
        "official_winner_team_id": official_winner_team_id,
    }


def stat(offense: float, defense: float, sos: float = 0.5, form: str = "5-5") -> dict:
    return {
        "overall_efficiency": offense,
        "opponent_efficiency": defense,
        "sos": sos,
        "last_ten_games_record": form,
    }


def test_probability_is_symmetric() -> None:
    a = strength_from_stats(stat(115, 95))
    b = strength_from_stats(stat(105, 100))
    forward = win_probability(a, b, 1, 8)
    backward = win_probability(b, a, 8, 1)
    assert abs((forward + backward) - 1.0) < 1e-9


def test_probability_is_clamped() -> None:
    a = strength_from_stats(stat(140, 80))
    b = strength_from_stats(stat(85, 120))
    assert win_probability(a, b, 1, 16) <= MAX_PROBABILITY
    assert win_probability(b, a, 16, 1) >= MIN_PROBABILITY


def test_missing_stats_are_not_invented() -> None:
    rows = [game(1, 1, "Alpha", "Beta")]
    predictions, skipped = build_predictions(rows, {"Alpha": stat(110, 100)})
    assert predictions == []
    assert skipped == 1


def test_projection_fills_the_next_round() -> None:
    rows = [
        game(1, 1, "Alpha", "Beta", seed_a=1, seed_b=16, next_bracket_id=3, slot_in_next=1),
        game(2, 1, "Gamma", "Delta", seed_a=8, seed_b=9, next_bracket_id=3, slot_in_next=2),
        game(3, 2, "", "", seed_a=1, seed_b=1, next_bracket_id=4, slot_in_next=1),
    ]
    stats = {
        "Alpha": stat(120, 95),
        "Beta": stat(95, 110),
        "Gamma": stat(112, 100),
        "Delta": stat(104, 104),
    }
    predictions, skipped = build_predictions(rows, stats)
    assert skipped == 0
    by_id = {row.bracket_id: row for row in predictions}
    assert set(by_id) == {1, 2, 3}
    assert by_id[3].team_a_name == by_id[1].winner_name
    assert by_id[3].team_b_name == by_id[2].winner_name
    assert by_id[3].projected is True


def test_official_winner_advances_even_when_the_model_disagrees() -> None:
    rows = [
        game(
            1,
            1,
            "Alpha",
            "Beta",
            seed_a=1,
            seed_b=16,
            next_bracket_id=3,
            slot_in_next=1,
            status="final",
            official_winner_team_id=101,  # Beta (team_b) wins in real life.
        ),
        game(2, 1, "Gamma", "Delta", seed_a=8, seed_b=9, next_bracket_id=3, slot_in_next=2),
        game(3, 2, "", "", seed_a=1, seed_b=1),
    ]
    stats = {
        "Alpha": stat(120, 95),
        "Beta": stat(95, 110),
        "Gamma": stat(112, 100),
        "Delta": stat(104, 104),
    }
    predictions, _ = build_predictions(rows, stats)
    by_id = {row.bracket_id: row for row in predictions}
    assert by_id[1].winner_name == "Alpha"
    assert by_id[3].team_a_name == "Beta"
