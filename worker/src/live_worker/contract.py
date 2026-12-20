"""The worker output contract. Keep this in sync with docs/worker-contract.md."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field, field_validator

SCHEMA_VERSION = 1


class TeamStat(BaseModel):
    team_name: str
    values: dict[str, Any] = Field(default_factory=dict)
    as_of: str = ""


class PredictedGame(BaseModel):
    bracket_id: int
    team_a_team_id: int = 0
    team_a_name: str = ""
    team_a_seed: int = 16
    team_b_team_id: int = 0
    team_b_name: str = ""
    team_b_seed: int = 16
    winner_team_id: int = 0
    winner_name: str
    win_probability: float
    factors: list[str] = Field(default_factory=list)
    summary: str = ""
    projected: bool = False

    @field_validator("win_probability")
    @classmethod
    def bounded(cls, value: float) -> float:
        if not 0.0 <= value <= 1.0:
            raise ValueError("win_probability must be between 0 and 1")
        return value


class ModelPayload(BaseModel):
    schema_version: int = SCHEMA_VERSION
    kind: str = "model"
    season: int
    model_version: str = ""
    generated_at: str = ""
    games: list[PredictedGame] = Field(default_factory=list)
    team_stats: list[TeamStat] = Field(default_factory=list)


class NewsArticle(BaseModel):
    id: str
    headline: str
    summary: str = ""
    url: str = ""
    source: str = "espn"
    published_at: str = ""
    teams: list[str] = Field(default_factory=list)
    sentiment: float = 0.0
    sentiment_label: str = "neutral"


class NewsPayload(BaseModel):
    schema_version: int = SCHEMA_VERSION
    kind: str = "news"
    season: int
    model_version: str = "espn-news"
    generated_at: str = ""
    items: list[NewsArticle] = Field(default_factory=list)


class StatsPayload(BaseModel):
    schema_version: int = SCHEMA_VERSION
    kind: str = "stats"
    season: int
    model_version: str = ""
    generated_at: str = ""
    games: list[PredictedGame] = Field(default_factory=list)
    team_stats: list[TeamStat] = Field(default_factory=list)


class BracketSide(BaseModel):
    team_id: int = 0
    name: str = ""
    seed: int = 16
    score: int = 0


class BracketGame(BaseModel):
    bracket_id: int
    next_bracket_id: int = 0
    slot_in_next: int = 0
    round_number: int
    round_label: str
    region: str
    status: str = "scheduled"
    state_label: str = ""
    starts_at: str = ""
    venue: str = ""
    team_a: BracketSide = Field(default_factory=BracketSide)
    team_b: BracketSide = Field(default_factory=BracketSide)
    official_winner_team_id: int = 0
    state_is_official: bool = False


class BracketPayload(BaseModel):
    schema_version: int = SCHEMA_VERSION
    kind: str = "bracket"
    season: int
    ncaa_season_year: int
    title: str
    generated_at: str = ""
    games: list[BracketGame] = Field(default_factory=list)
