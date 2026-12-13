from __future__ import annotations

import gzip
import hashlib
import json
import mimetypes
import sqlite3
import urllib.parse
import urllib.request
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from html import unescape
from pathlib import Path
from typing import Any

from .defaults import DEFAULT_SOURCES
from .schema import SCHEMA_SQL


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _decode_feed_text(value: Any) -> Any:
    if isinstance(value, str):
        return unescape(value)
    return value


@dataclass(slots=True)
class SnapshotRecord:
    id: int
    source_slug: str
    url: str
    checksum_sha256: str
    storage_path: str
    fetched_at: str


class OfficialCBBStore:
    LEGACY_FOREIGN_KEY_REPLACEMENTS = {
        "source_registry_legacy": "source_registry",
        "document_snapshots_legacy_fk": "document_snapshots",
        "source_watches_legacy_fk": "source_watches",
    }
    LEGACY_FOREIGN_KEY_REBUILD_ORDER = {
        "document_snapshots": 10,
        "source_watches": 20,
        "source_watch_runs": 30,
        "data_checkpoint_entries": 40,
        "roster_memberships": 50,
        "games": 60,
        "availability_reports": 70,
        "team_stat_snapshots": 80,
        "tournament_games": 90,
    }

    def __init__(self, db_path: str | Path, snapshots_dir: str | Path | None = None) -> None:
        self.db_path = Path(db_path)
        self.snapshots_dir = (
            Path(snapshots_dir) if snapshots_dir else self.db_path.parent / "snapshots"
        )
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.snapshots_dir.mkdir(parents=True, exist_ok=True)

    def connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA busy_timeout = 5000")
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA journal_mode = WAL")
        conn.execute("PRAGMA synchronous = NORMAL")
        conn.execute("PRAGMA temp_store = MEMORY")
        return conn

    @contextmanager
    def session(self):
        conn = self.connect()
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def initialize(self) -> None:
        with self.session() as conn:
            conn.executescript(SCHEMA_SQL)
            self._migrate_source_registry_authority_levels(conn)
            self._repair_legacy_source_registry_foreign_keys(conn)
            self._repair_remaining_legacy_foreign_keys(conn)
            self._normalize_html_entities(conn)
            self._ensure_performance_indexes(conn)

    def seed_default_sources(self) -> None:
        for source in DEFAULT_SOURCES:
            self.register_source(**source)

    def register_source(
        self,
        slug: str,
        authority_level: str,
        name: str,
        base_url: str | None = None,
        allowed_hosts: list[str] | None = None,
        notes: str | None = None,
    ) -> int:
        with self.session() as conn:
            conn.execute(
                """
                INSERT INTO source_registry (
                    slug, authority_level, name, base_url, allowed_hosts_json, notes
                )
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(slug) DO UPDATE SET
                    authority_level = excluded.authority_level,
                    name = excluded.name,
                    base_url = excluded.base_url,
                    allowed_hosts_json = excluded.allowed_hosts_json,
                    notes = excluded.notes
                """,
                (
                    slug,
                    authority_level,
                    name,
                    base_url,
                    json.dumps(allowed_hosts or []),
                    notes,
                ),
            )
            row = conn.execute("SELECT id FROM source_registry WHERE slug = ?", (slug,)).fetchone()
            return int(row["id"])

    def list_sources(self) -> list[sqlite3.Row]:
        with self.session() as conn:
            return conn.execute(
                """
                SELECT id, slug, authority_level, name, base_url, allowed_hosts_json, notes
                FROM source_registry
                ORDER BY authority_level, slug
                """
            ).fetchall()

    def list_document_snapshots(
        self,
        limit: int = 50,
        source_slug: str | None = None,
    ) -> list[sqlite3.Row]:
        limit = max(1, min(limit, 500))
        query = """
            SELECT
                ds.id,
                sr.slug AS source_slug,
                ds.team_id,
                ds.season,
                ds.conference_code,
                ds.url,
                ds.title,
                ds.published_at,
                ds.fetched_at,
                ds.content_type,
                ds.checksum_sha256,
                ds.storage_path,
                ds.parser_hint
            FROM document_snapshots ds
            JOIN source_registry sr ON sr.id = ds.source_id
        """
        params: list[Any] = []
        if source_slug:
            query += " WHERE sr.slug = ?"
            params.append(source_slug)
        query += " ORDER BY ds.id DESC LIMIT ?"
        params.append(limit)

        with self.session() as conn:
            return conn.execute(query, params).fetchall()

    def get_document_snapshot(self, snapshot_id: int) -> sqlite3.Row | None:
        with self.session() as conn:
            return conn.execute(
                """
                SELECT
                    ds.id,
                    sr.slug AS source_slug,
                    ds.source_id,
                    ds.team_id,
                    ds.season,
                    ds.conference_code,
                    ds.url,
                    ds.title,
                    ds.published_at,
                    ds.fetched_at,
                    ds.content_type,
                    ds.checksum_sha256,
                    ds.storage_path,
                    ds.parser_hint
                FROM document_snapshots ds
                JOIN source_registry sr ON sr.id = ds.source_id
                WHERE ds.id = ?
                """,
                (snapshot_id,),
            ).fetchone()

    def read_document_snapshot_content(self, snapshot_id: int) -> bytes:
        row = self.get_document_snapshot(snapshot_id)
        if row is None:
            raise ValueError(f"Snapshot {snapshot_id} was not found.")
        with gzip.open(Path(row["storage_path"]), "rb") as handle:
            return handle.read()

    def list_team_context_snapshots(
        self,
        season: int,
        parser_hints: list[str],
        *,
        team_id: int | None = None,
        limit: int = 500,
    ) -> list[sqlite3.Row]:
        if not parser_hints:
            return []
        limit = max(1, min(limit, 1000))
        placeholders = ", ".join("?" for _ in parser_hints)
        query = f"""
            SELECT
                ds.id,
                sr.slug AS source_slug,
                ds.team_id,
                ds.season,
                ds.url,
                ds.title,
                ds.published_at,
                ds.fetched_at,
                ds.content_type,
                ds.checksum_sha256,
                ds.storage_path,
                ds.parser_hint
            FROM document_snapshots ds
            JOIN source_registry sr ON sr.id = ds.source_id
            WHERE ds.season = ?
              AND ds.team_id IS NOT NULL
              AND ds.parser_hint IN ({placeholders})
        """
        params: list[Any] = [season, *parser_hints]
        if team_id is not None:
            query += " AND ds.team_id = ?"
            params.append(team_id)
        query += " ORDER BY ds.id DESC LIMIT ?"
        params.append(limit)
        with self.session() as conn:
            return conn.execute(query, params).fetchall()

    def list_teams(self, limit: int = 100) -> list[sqlite3.Row]:
        limit = max(1, min(limit, 500))
        with self.session() as conn:
            return conn.execute(
                """
                SELECT
                    id,
                    ncaa_team_id,
                    school_slug,
                    display_name,
                    short_name,
                    conference,
                    division,
                    official_site_url,
                    ncaa_stats_url,
                    active
                FROM teams
                ORDER BY display_name
                LIMIT ?
                """,
                (limit,),
            ).fetchall()

    def count_sources(self) -> int:
        with self.session() as conn:
            row = conn.execute("SELECT COUNT(*) AS value FROM source_registry").fetchone()
            return int(row["value"])

    def count_snapshots(self) -> int:
        with self.session() as conn:
            row = conn.execute("SELECT COUNT(*) AS value FROM document_snapshots").fetchone()
            return int(row["value"])

    def count_teams(self) -> int:
        with self.session() as conn:
            row = conn.execute("SELECT COUNT(*) AS value FROM teams").fetchone()
            return int(row["value"])

    def count_tournaments(self) -> int:
        with self.session() as conn:
            row = conn.execute("SELECT COUNT(*) AS value FROM tournaments").fetchone()
            return int(row["value"])

    def count_source_watches(self) -> int:
        with self.session() as conn:
            row = conn.execute("SELECT COUNT(*) AS value FROM source_watches").fetchone()
            return int(row["value"])

    def count_active_source_watches(self) -> int:
        with self.session() as conn:
            row = conn.execute(
                "SELECT COUNT(*) AS value FROM source_watches WHERE active = 1"
            ).fetchone()
            return int(row["value"])

    def get_board_state_snapshot(self, season: int | None = None) -> dict[str, Any] | None:
        with self.session() as conn:
            resolved_season = season
            if resolved_season is None:
                latest = conn.execute(
                    "SELECT season FROM tournaments ORDER BY season DESC, id DESC LIMIT 1"
                ).fetchone()
                if latest is None:
                    return None
                resolved_season = int(latest["season"])

            tournament_row = conn.execute(
                """
                SELECT
                    COUNT(*) AS tournament_count,
                    MAX(updated_at) AS latest_tournament_updated_at
                FROM tournaments
                WHERE season = ?
                """,
                (resolved_season,),
            ).fetchone()
            game_row = conn.execute(
                """
                SELECT
                    COUNT(*) AS game_count,
                    MAX(tg.updated_at) AS latest_game_updated_at,
                    MAX(COALESCE(tg.source_document_id, 0)) AS latest_game_source_document_id
                FROM tournament_games tg
                JOIN tournaments t ON t.id = tg.tournament_id
                WHERE t.season = ?
                """,
                (resolved_season,),
            ).fetchone()
            team_stat_row = conn.execute(
                """
                SELECT
                    COUNT(*) AS team_stat_count,
                    MAX(ts.as_of_date) AS latest_team_stat_as_of_date,
                    MAX(COALESCE(ts.source_document_id, 0)) AS latest_team_stat_source_document_id
                FROM team_stat_snapshots ts
                JOIN tournaments t ON t.id = ts.tournament_id
                WHERE t.season = ?
                """,
                (resolved_season,),
            ).fetchone()
            evaluation_row = conn.execute(
                """
                SELECT
                    COUNT(*) AS evaluation_count,
                    MAX(evaluated_at) AS latest_evaluated_at
                FROM bracket_prediction_evaluations
                WHERE season = ?
                """,
                (resolved_season,),
            ).fetchone()

        payload = {
            "season": resolved_season,
            "tournament_count": int(tournament_row["tournament_count"] or 0),
            "latest_tournament_updated_at": tournament_row["latest_tournament_updated_at"],
            "game_count": int(game_row["game_count"] or 0),
            "latest_game_updated_at": game_row["latest_game_updated_at"],
            "latest_game_source_document_id": int(
                game_row["latest_game_source_document_id"] or 0
            ),
            "team_stat_count": int(team_stat_row["team_stat_count"] or 0),
            "latest_team_stat_as_of_date": team_stat_row["latest_team_stat_as_of_date"],
            "latest_team_stat_source_document_id": int(
                team_stat_row["latest_team_stat_source_document_id"] or 0
            ),
            "evaluation_count": int(evaluation_row["evaluation_count"] or 0),
            "latest_evaluated_at": evaluation_row["latest_evaluated_at"],
        }
        payload_json = json.dumps(payload, sort_keys=True, separators=(",", ":"))
        payload["board_revision"] = hashlib.sha256(payload_json.encode("utf-8")).hexdigest()[:16]
        return payload

    def list_tournaments(self) -> list[sqlite3.Row]:
        with self.session() as conn:
            return conn.execute(
                """
                SELECT
                    t.id,
                    t.slug,
                    t.season,
                    t.ncaa_season_year,
                    t.title,
                    t.division,
                    t.gender,
                    t.official_bracket_url,
                    t.team_stats_url,
                    COUNT(DISTINCT tg.id) AS game_count,
                    COUNT(DISTINCT ts.id) AS team_stat_count
                FROM tournaments t
                LEFT JOIN tournament_games tg ON tg.tournament_id = t.id
                LEFT JOIN team_stat_snapshots ts ON ts.tournament_id = t.id
                GROUP BY t.id
                ORDER BY t.season DESC, t.id DESC
                """
            ).fetchall()

    def get_tournament(self, season: int) -> sqlite3.Row | None:
        with self.session() as conn:
            return conn.execute(
                """
                SELECT
                    t.id,
                    t.slug,
                    t.season,
                    t.ncaa_season_year,
                    t.title,
                    t.division,
                    t.gender,
                    t.official_bracket_url,
                    t.team_stats_url,
                    COUNT(DISTINCT tg.id) AS game_count,
                    COUNT(DISTINCT ts.id) AS team_stat_count
                FROM tournaments t
                LEFT JOIN tournament_games tg ON tg.tournament_id = t.id
                LEFT JOIN team_stat_snapshots ts ON ts.tournament_id = t.id
                WHERE t.season = ?
                GROUP BY t.id
                """,
                (season,),
            ).fetchone()

    def list_tournament_games(self, season: int) -> list[sqlite3.Row]:
        with self.session() as conn:
            return conn.execute(
                """
                SELECT
                    tg.id,
                    tg.bracket_id,
                    tg.contest_id,
                    tg.championship_id,
                    tg.start_date,
                    tg.start_time_epoch,
                    tg.has_start_time,
                    tg.game_state,
                    tg.game_state_code,
                    tg.gamestate_display,
                    tg.status_code_display,
                    tg.current_period,
                    tg.contest_clock,
                    tg.period,
                    tg.victor_game_position,
                    tg.victor_bracket_id,
                    tg.broadcaster_id,
                    tg.broadcaster_name,
                    tg.venue_id,
                    tg.venue_name,
                    tg.winner_of_json,
                    tg.source_document_id,
                    tr.round_number,
                    tr.title AS round_title,
                    tr.subtitle AS round_subtitle,
                    tr.label AS round_label,
                    rg.section_id AS region_section_id,
                    rg.position AS region_position,
                    rg.title AS region_title,
                    rg.abbreviation AS region_abbreviation
                FROM tournament_games tg
                JOIN tournaments t ON t.id = tg.tournament_id
                JOIN tournament_rounds tr ON tr.id = tg.round_id
                LEFT JOIN tournament_regions rg ON rg.id = tg.region_id
                WHERE t.season = ?
                ORDER BY tr.round_number, COALESCE(rg.position, ''), tg.bracket_id
                """,
                (season,),
            ).fetchall()

    def list_tournament_game_teams(self, season: int) -> list[sqlite3.Row]:
        with self.session() as conn:
            return conn.execute(
                """
                SELECT
                    tgt.id,
                    tgt.tournament_game_id,
                    tgt.slot_number,
                    tgt.team_id,
                    tgt.ncaa_team_id,
                    tgt.display_name,
                    tgt.short_name,
                    tgt.seo_name,
                    tgt.nickname,
                    tgt.seed,
                    tgt.color,
                    tgt.wins,
                    tgt.losses,
                    tgt.score,
                    tgt.is_top,
                    tgt.is_home,
                    tgt.is_winner,
                    tg.bracket_id
                FROM tournament_game_teams tgt
                JOIN tournament_games tg ON tg.id = tgt.tournament_game_id
                JOIN tournaments t ON t.id = tg.tournament_id
                WHERE t.season = ?
                ORDER BY tg.bracket_id, tgt.slot_number
                """,
                (season,),
            ).fetchall()

    def list_team_stat_snapshots(self, season: int, limit: int = 200) -> list[sqlite3.Row]:
        limit = max(1, min(limit, 500))
        with self.session() as conn:
            return conn.execute(
                """
                SELECT
                    tss.id,
                    tss.team_id,
                    tm.ncaa_team_id,
                    tm.display_name,
                    tm.short_name,
                    tss.season,
                    tss.as_of_date,
                    tss.metric_set,
                    tss.seed,
                    tss.market,
                    tss.netranking,
                    tss.awp,
                    tss.sos,
                    tss.values_json,
                    tss.source_document_id
                FROM team_stat_snapshots tss
                JOIN tournaments t ON t.id = tss.tournament_id
                JOIN teams tm ON tm.id = tss.team_id
                WHERE t.season = ?
                ORDER BY tss.seed, tm.display_name
                LIMIT ?
                """,
                (season, limit),
            ).fetchall()

    def create_bracket_prediction_run(
        self,
        season: int,
        simulations: int,
        model_version: str,
        calibration_summary: dict[str, Any] | None = None,
    ) -> int:
        with self.session() as conn:
            tournament = conn.execute(
                "SELECT id FROM tournaments WHERE season = ?",
                (season,),
            ).fetchone()
            if tournament is None:
                raise ValueError(f"No tournament found for season {season}.")
            cur = conn.execute(
                """
                INSERT INTO bracket_prediction_runs (
                    tournament_id, season, simulations, model_version, calibration_summary_json
                )
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    int(tournament["id"]),
                    season,
                    simulations,
                    model_version,
                    json.dumps(calibration_summary or {}, sort_keys=True),
                ),
            )
            return int(cur.lastrowid)

    def record_bracket_prediction_matchups(
        self,
        run_id: int,
        matchups: list[dict[str, Any]],
    ) -> None:
        if not matchups:
            return
        with self.session() as conn:
            conn.executemany(
                """
                INSERT INTO bracket_prediction_matchups (
                    run_id, tournament_game_id, bracket_id, round_number, round_label, region,
                    team_a_team_id, team_a_name, team_a_seed,
                    team_b_team_id, team_b_name, team_b_seed,
                    predicted_winner_team_id, predicted_winner_name, predicted_winner_seed,
                    favorite_team_id, favorite_team_name, favorite_win_probability,
                    simulated_win_pct, seed_gap_bucket, state_status, state_label,
                    state_is_official, explanation_summary
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        run_id,
                        matchup["tournament_game_id"],
                        matchup["bracket_id"],
                        matchup["round_number"],
                        matchup["round_label"],
                        matchup["region"],
                        matchup.get("team_a_team_id"),
                        matchup["team_a_name"],
                        matchup["team_a_seed"],
                        matchup.get("team_b_team_id"),
                        matchup["team_b_name"],
                        matchup["team_b_seed"],
                        matchup.get("predicted_winner_team_id"),
                        matchup["predicted_winner_name"],
                        matchup["predicted_winner_seed"],
                        matchup.get("favorite_team_id"),
                        matchup["favorite_team_name"],
                        matchup["favorite_win_probability"],
                        matchup["simulated_win_pct"],
                        matchup["seed_gap_bucket"],
                        matchup["state_status"],
                        matchup["state_label"],
                        int(bool(matchup["state_is_official"])),
                        matchup.get("explanation_summary"),
                    )
                    for matchup in matchups
                ],
            )

    def list_bracket_prediction_runs(
        self,
        season: int,
        limit: int = 10,
    ) -> list[sqlite3.Row]:
        limit = max(1, min(limit, 50))
        with self.session() as conn:
            return conn.execute(
                """
                SELECT
                    bpr.id,
                    bpr.season,
                    bpr.simulations,
                    bpr.model_version,
                    bpr.created_at,
                    COUNT(bpm.id) AS matchup_count
                FROM bracket_prediction_runs bpr
                LEFT JOIN bracket_prediction_matchups bpm ON bpm.run_id = bpr.id
                WHERE bpr.season = ?
                GROUP BY
                    bpr.id,
                    bpr.season,
                    bpr.simulations,
                    bpr.model_version,
                    bpr.created_at
                ORDER BY bpr.id DESC
                LIMIT ?
                """,
                (season, limit),
            ).fetchall()

    def summarize_bracket_prediction_activity(self, season: int) -> sqlite3.Row | None:
        with self.session() as conn:
            return conn.execute(
                """
                SELECT
                    COUNT(DISTINCT bpr.id) AS run_count,
                    COUNT(bpm.id) AS stored_matchup_count,
                    COUNT(bpe.id) AS evaluated_prediction_count,
                    MAX(bpr.created_at) AS latest_run_at
                FROM bracket_prediction_runs bpr
                LEFT JOIN bracket_prediction_matchups bpm ON bpm.run_id = bpr.id
                LEFT JOIN bracket_prediction_evaluations bpe
                    ON bpe.prediction_matchup_id = bpm.id
                WHERE bpr.season = ?
                """,
                (season,),
            ).fetchone()

    def list_latest_pregame_predictions(self, season: int) -> list[sqlite3.Row]:
        with self.session() as conn:
            return conn.execute(
                """
                WITH latest_runs AS (
                    SELECT
                        bpm.tournament_game_id,
                        MAX(bpm.run_id) AS latest_run_id
                    FROM bracket_prediction_matchups bpm
                    JOIN bracket_prediction_runs bpr ON bpr.id = bpm.run_id
                    WHERE bpr.season = ?
                      AND bpm.state_is_official = 0
                    GROUP BY bpm.tournament_game_id
                )
                SELECT
                    bpm.id,
                    bpm.run_id,
                    bpm.tournament_game_id,
                    bpm.bracket_id,
                    bpm.round_number,
                    bpm.round_label,
                    bpm.region,
                    bpm.team_a_team_id,
                    bpm.team_a_name,
                    bpm.team_a_seed,
                    bpm.team_b_team_id,
                    bpm.team_b_name,
                    bpm.team_b_seed,
                    bpm.predicted_winner_team_id,
                    bpm.predicted_winner_name,
                    bpm.predicted_winner_seed,
                    bpm.favorite_team_id,
                    bpm.favorite_team_name,
                    bpm.favorite_win_probability,
                    bpm.simulated_win_pct,
                    bpm.seed_gap_bucket,
                    bpm.state_status,
                    bpm.state_label,
                    bpm.state_is_official,
                    bpm.explanation_summary,
                    bpr.created_at AS predicted_at,
                    bpe.official_winner_team_id,
                    bpe.official_winner_name,
                    bpe.predicted_winner_correct,
                    bpe.evaluated_at
                FROM latest_runs
                JOIN bracket_prediction_matchups bpm
                    ON bpm.tournament_game_id = latest_runs.tournament_game_id
                   AND bpm.run_id = latest_runs.latest_run_id
                JOIN bracket_prediction_runs bpr ON bpr.id = bpm.run_id
                LEFT JOIN bracket_prediction_evaluations bpe
                    ON bpe.prediction_matchup_id = bpm.id
                ORDER BY bpm.round_number, bpm.bracket_id
                """,
                (season,),
            ).fetchall()

    def count_latest_pregame_predictions(self, season: int) -> int:
        with self.session() as conn:
            row = conn.execute(
                """
                WITH latest_runs AS (
                    SELECT
                        bpm.tournament_game_id,
                        MAX(bpm.run_id) AS latest_run_id
                    FROM bracket_prediction_matchups bpm
                    JOIN bracket_prediction_runs bpr ON bpr.id = bpm.run_id
                    WHERE bpr.season = ?
                      AND bpm.state_is_official = 0
                    GROUP BY bpm.tournament_game_id
                )
                SELECT COUNT(*) AS value
                FROM latest_runs
                """,
                (season,),
            ).fetchone()
            return int(row["value"] if row is not None else 0)

    def upsert_bracket_prediction_evaluation(
        self,
        *,
        prediction_matchup_id: int,
        tournament_game_id: int,
        season: int,
        bracket_id: int,
        round_number: int,
        round_label: str,
        seed_gap_bucket: str,
        official_winner_name: str,
        official_winner_team_id: int | None,
        predicted_winner_name: str,
        predicted_winner_team_id: int | None,
        predicted_winner_correct: bool,
        favorite_team_name: str,
        favorite_team_id: int | None,
        favorite_win_probability: float,
        favorite_outcome: float,
        favorite_won: bool,
        brier_score: float,
        log_loss: float,
    ) -> int:
        with self.session() as conn:
            conn.execute(
                """
                INSERT INTO bracket_prediction_evaluations (
                    prediction_matchup_id, tournament_game_id, season, bracket_id, round_number,
                    round_label, seed_gap_bucket, official_winner_team_id, official_winner_name,
                    predicted_winner_team_id, predicted_winner_name, predicted_winner_correct,
                    favorite_team_id, favorite_team_name, favorite_win_probability,
                    favorite_outcome, favorite_won, brier_score, log_loss
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(prediction_matchup_id)
                DO UPDATE SET
                    tournament_game_id = excluded.tournament_game_id,
                    season = excluded.season,
                    bracket_id = excluded.bracket_id,
                    round_number = excluded.round_number,
                    round_label = excluded.round_label,
                    seed_gap_bucket = excluded.seed_gap_bucket,
                    official_winner_team_id = excluded.official_winner_team_id,
                    official_winner_name = excluded.official_winner_name,
                    predicted_winner_team_id = excluded.predicted_winner_team_id,
                    predicted_winner_name = excluded.predicted_winner_name,
                    predicted_winner_correct = excluded.predicted_winner_correct,
                    favorite_team_id = excluded.favorite_team_id,
                    favorite_team_name = excluded.favorite_team_name,
                    favorite_win_probability = excluded.favorite_win_probability,
                    favorite_outcome = excluded.favorite_outcome,
                    favorite_won = excluded.favorite_won,
                    brier_score = excluded.brier_score,
                    log_loss = excluded.log_loss,
                    evaluated_at = CURRENT_TIMESTAMP
                """,
                (
                    prediction_matchup_id,
                    tournament_game_id,
                    season,
                    bracket_id,
                    round_number,
                    round_label,
                    seed_gap_bucket,
                    official_winner_team_id,
                    official_winner_name,
                    predicted_winner_team_id,
                    predicted_winner_name,
                    int(predicted_winner_correct),
                    favorite_team_id,
                    favorite_team_name,
                    favorite_win_probability,
                    favorite_outcome,
                    int(favorite_won),
                    brier_score,
                    log_loss,
                ),
            )
            row = conn.execute(
                """
                SELECT id
                FROM bracket_prediction_evaluations
                WHERE prediction_matchup_id = ?
                """,
                (prediction_matchup_id,),
            ).fetchone()
            return int(row["id"])

    def list_bracket_prediction_evaluations(self, season: int) -> list[sqlite3.Row]:
        with self.session() as conn:
            return conn.execute(
                """
                SELECT
                    bpe.id,
                    bpe.prediction_matchup_id,
                    bpe.tournament_game_id,
                    bpe.season,
                    bpe.bracket_id,
                    bpe.round_number,
                    bpe.round_label,
                    bpe.seed_gap_bucket,
                    bpe.official_winner_team_id,
                    bpe.official_winner_name,
                    bpe.predicted_winner_team_id,
                    bpe.predicted_winner_name,
                    bpe.predicted_winner_correct,
                    bpe.favorite_team_id,
                    bpe.favorite_team_name,
                    bpe.favorite_win_probability,
                    bpe.favorite_outcome,
                    bpe.favorite_won,
                    bpe.brier_score,
                    bpe.log_loss,
                    bpe.evaluated_at,
                    bpm.run_id,
                    bpm.state_status,
                    bpr.model_version,
                    bpr.created_at AS predicted_at
                FROM bracket_prediction_evaluations bpe
                JOIN bracket_prediction_matchups bpm ON bpm.id = bpe.prediction_matchup_id
                JOIN bracket_prediction_runs bpr ON bpr.id = bpm.run_id
                WHERE bpe.season = ?
                ORDER BY bpe.round_number, bpe.bracket_id
                """,
                (season,),
            ).fetchall()

    def list_team_seasons(self, season: int | None = None, limit: int = 500) -> list[sqlite3.Row]:
        limit = max(1, min(limit, 1000))
        query = """
            SELECT
                ts.id,
                ts.team_id,
                ts.season,
                ts.conference,
                ts.head_coach,
                ts.roster_url,
                ts.official_notes_url,
                ts.ncaa_stats_url,
                tm.display_name,
                tm.short_name,
                tm.school_slug
            FROM team_seasons ts
            JOIN teams tm ON tm.id = ts.team_id
        """
        params: list[Any] = []
        if season is not None:
            query += " WHERE ts.season = ?"
            params.append(season)
        query += " ORDER BY ts.season DESC, tm.display_name LIMIT ?"
        params.append(limit)
        with self.session() as conn:
            return conn.execute(query, params).fetchall()

    def list_team_roster_members(self, team_id: int, season: int) -> list[sqlite3.Row]:
        with self.session() as conn:
            return conn.execute(
                """
                SELECT
                    rm.id,
                    rm.team_season_id,
                    rm.player_id,
                    rm.jersey_number,
                    rm.position,
                    rm.role,
                    rm.active_on_roster,
                    rm.started_on,
                    rm.ended_on,
                    rm.source_document_id,
                    p.ncaa_player_id,
                    p.full_name,
                    p.first_name,
                    p.last_name,
                    p.position AS player_position,
                    p.class_year,
                    p.height_inches,
                    p.weight_lbs,
                    p.hometown,
                    p.official_profile_url
                FROM roster_memberships rm
                JOIN team_seasons ts ON ts.id = rm.team_season_id
                JOIN players p ON p.id = rm.player_id
                WHERE ts.team_id = ? AND ts.season = ?
                ORDER BY rm.active_on_roster DESC, p.full_name
                """,
                (team_id, season),
            ).fetchall()

    def mark_missing_roster_members_inactive(
        self,
        team_season_id: int,
        active_player_ids: list[int],
        *,
        source_document_id: int | None = None,
    ) -> None:
        with self.session() as conn:
            if active_player_ids:
                placeholders = ", ".join("?" for _ in active_player_ids)
                conn.execute(
                    f"""
                    UPDATE roster_memberships
                    SET active_on_roster = 0,
                        ended_on = COALESCE(ended_on, CURRENT_TIMESTAMP),
                        source_document_id = COALESCE(?, source_document_id)
                    WHERE team_season_id = ?
                      AND player_id NOT IN ({placeholders})
                    """,
                    (source_document_id, team_season_id, *active_player_ids),
                )
            else:
                conn.execute(
                    """
                    UPDATE roster_memberships
                    SET active_on_roster = 0,
                        ended_on = COALESCE(ended_on, CURRENT_TIMESTAMP),
                        source_document_id = COALESCE(?, source_document_id)
                    WHERE team_season_id = ?
                    """,
                    (source_document_id, team_season_id),
                )

    def list_team_availability_reports(self, team_id: int, season: int) -> list[sqlite3.Row]:
        with self.session() as conn:
            return conn.execute(
                """
                SELECT
                    ar.id,
                    ar.player_id,
                    ar.team_id,
                    ar.game_id,
                    ar.report_date,
                    ar.status,
                    ar.detail,
                    ar.expected_minutes,
                    ar.confidence,
                    ar.source_document_id,
                    ar.is_official,
                    p.full_name,
                    p.position,
                    p.class_year
                FROM availability_reports ar
                JOIN players p ON p.id = ar.player_id
                LEFT JOIN document_snapshots ds ON ds.id = ar.source_document_id
                WHERE ar.team_id = ?
                  AND (ds.season = ? OR ds.season IS NULL)
                ORDER BY ar.report_date DESC, ar.id DESC
                """,
                (team_id, season),
            ).fetchall()

    def list_recent_team_games(
        self,
        team_id: int,
        season: int,
        limit: int = 8,
    ) -> list[sqlite3.Row]:
        limit = max(1, min(limit, 20))
        with self.session() as conn:
            return conn.execute(
                """
                SELECT
                    g.id,
                    g.ncaa_game_id,
                    g.season,
                    g.scheduled_at,
                    g.status,
                    g.round,
                    g.bracket_region,
                    g.home_team_id,
                    g.away_team_id,
                    g.winning_team_id
                FROM games g
                WHERE g.season = ?
                  AND g.status = 'final'
                  AND (g.home_team_id = ? OR g.away_team_id = ?)
                ORDER BY COALESCE(g.scheduled_at, '') DESC, g.id DESC
                LIMIT ?
                """,
                (season, team_id, team_id, limit),
            ).fetchall()

    def list_player_game_stats_for_team_games(
        self,
        team_id: int,
        game_ids: list[int],
    ) -> list[sqlite3.Row]:
        if not game_ids:
            return []
        placeholders = ", ".join("?" for _ in game_ids)
        with self.session() as conn:
            return conn.execute(
                f"""
                SELECT
                    pgs.id,
                    pgs.game_id,
                    pgs.team_id,
                    pgs.player_id,
                    pgs.started,
                    pgs.availability_status,
                    pgs.minutes,
                    pgs.points,
                    pgs.rebounds,
                    pgs.assists,
                    g.scheduled_at,
                    p.full_name,
                    p.position,
                    p.class_year
                FROM player_game_stats pgs
                JOIN games g ON g.id = pgs.game_id
                JOIN players p ON p.id = pgs.player_id
                WHERE pgs.team_id = ?
                  AND pgs.game_id IN ({placeholders})
                ORDER BY COALESCE(g.scheduled_at, '') DESC, pgs.game_id DESC, p.full_name
                """,
                (team_id, *game_ids),
            ).fetchall()

    def list_latest_derived_feature_snapshots(
        self,
        season: int,
        feature_set: str,
        *,
        entity_type: str = "team",
    ) -> list[sqlite3.Row]:
        with self.session() as conn:
            return conn.execute(
                """
                SELECT
                    dfs.id,
                    dfs.entity_type,
                    dfs.entity_id,
                    dfs.season,
                    dfs.as_of_date,
                    dfs.feature_set,
                    dfs.values_json,
                    dfs.source_basis_json
                FROM derived_feature_snapshots dfs
                JOIN (
                    SELECT entity_id, MAX(as_of_date) AS max_as_of_date
                    FROM derived_feature_snapshots
                    WHERE season = ? AND feature_set = ? AND entity_type = ?
                    GROUP BY entity_id
                ) latest
                    ON latest.entity_id = dfs.entity_id
                   AND latest.max_as_of_date = dfs.as_of_date
                WHERE dfs.season = ? AND dfs.feature_set = ? AND dfs.entity_type = ?
                ORDER BY dfs.entity_id
                """,
                (season, feature_set, entity_type, season, feature_set, entity_type),
            ).fetchall()

    def create_source_watch(
        self,
        source_slug: str,
        url: str,
        label: str,
        watch_type: str = "document",
        parser_hint: str | None = None,
        team_id: int | None = None,
        season: int | None = None,
        conference_code: str | None = None,
        poll_interval_minutes: int = 60,
        active: bool = True,
    ) -> int:
        source = self._get_source(source_slug)
        self._assert_allowed_host(source, url)
        with self.session() as conn:
            conn.execute(
                """
                INSERT INTO source_watches (
                    source_id, team_id, season, conference_code, label, url, watch_type,
                    parser_hint, poll_interval_minutes, active
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(source_id, url) DO UPDATE SET
                    team_id = excluded.team_id,
                    season = excluded.season,
                    conference_code = excluded.conference_code,
                    label = excluded.label,
                    watch_type = excluded.watch_type,
                    parser_hint = excluded.parser_hint,
                    poll_interval_minutes = excluded.poll_interval_minutes,
                    active = excluded.active,
                    updated_at = CURRENT_TIMESTAMP
                """,
                (
                    source["id"],
                    team_id,
                    season,
                    conference_code,
                    label,
                    url,
                    watch_type,
                    parser_hint,
                    poll_interval_minutes,
                    int(active),
                ),
            )
            row = conn.execute(
                """
                SELECT id FROM source_watches
                WHERE source_id = ? AND url = ?
                """,
                (source["id"], url),
            ).fetchone()
            return int(row["id"])

    def list_source_watches(
        self,
        active_only: bool = False,
        limit: int = 200,
    ) -> list[sqlite3.Row]:
        limit = max(1, min(limit, 1000))
        query = """
            SELECT
                sw.id,
                sr.slug AS source_slug,
                sr.name AS source_name,
                sw.team_id,
                tm.display_name AS team_display_name,
                sw.season,
                sw.conference_code,
                sw.label,
                sw.url,
                sw.watch_type,
                sw.parser_hint,
                sw.poll_interval_minutes,
                sw.active,
                sw.last_snapshot_id,
                sw.last_checked_at,
                sw.last_changed_at,
                sw.last_status_code,
                sw.last_error,
                sw.created_at,
                sw.updated_at
            FROM source_watches sw
            JOIN source_registry sr ON sr.id = sw.source_id
            LEFT JOIN teams tm ON tm.id = sw.team_id
        """
        params: list[Any] = []
        if active_only:
            query += " WHERE sw.active = 1"
        query += " ORDER BY sw.active DESC, sw.label, sw.id LIMIT ?"
        params.append(limit)
        with self.session() as conn:
            return conn.execute(query, params).fetchall()

    def get_source_watch(self, watch_id: int) -> sqlite3.Row | None:
        with self.session() as conn:
            return conn.execute(
                """
                SELECT
                    sw.*,
                    sr.slug AS source_slug,
                    sr.name AS source_name,
                    tm.display_name AS team_display_name
                FROM source_watches sw
                JOIN source_registry sr ON sr.id = sw.source_id
                LEFT JOIN teams tm ON tm.id = sw.team_id
                WHERE sw.id = ?
                """,
                (watch_id,),
            ).fetchone()

    def list_source_watch_runs(
        self,
        watch_id: int | None = None,
        limit: int = 100,
    ) -> list[sqlite3.Row]:
        limit = max(1, min(limit, 1000))
        query = """
            SELECT
                swr.id,
                swr.watch_id,
                sw.label AS watch_label,
                swr.started_at,
                swr.finished_at,
                swr.outcome,
                swr.status_code,
                swr.snapshot_id,
                swr.checksum_sha256,
                swr.error_text
            FROM source_watch_runs swr
            JOIN source_watches sw ON sw.id = swr.watch_id
        """
        params: list[Any] = []
        if watch_id is not None:
            query += " WHERE swr.watch_id = ?"
            params.append(watch_id)
        query += " ORDER BY swr.id DESC LIMIT ?"
        params.append(limit)
        with self.session() as conn:
            return conn.execute(query, params).fetchall()

    def list_data_checkpoints(self, limit: int = 100) -> list[sqlite3.Row]:
        limit = max(1, min(limit, 500))
        with self.session() as conn:
            return conn.execute(
                """
                SELECT
                    id,
                    label,
                    note,
                    active_watch_count,
                    captured_watch_count,
                    created_at
                FROM data_checkpoints
                ORDER BY id DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()

    def get_data_checkpoint(self, checkpoint_id: int) -> sqlite3.Row | None:
        with self.session() as conn:
            return conn.execute(
                """
                SELECT
                    id,
                    label,
                    note,
                    active_watch_count,
                    captured_watch_count,
                    created_at
                FROM data_checkpoints
                WHERE id = ?
                """,
                (checkpoint_id,),
            ).fetchone()

    def list_data_checkpoint_entries(self, checkpoint_id: int) -> list[sqlite3.Row]:
        with self.session() as conn:
            return conn.execute(
                """
                SELECT
                    dce.id,
                    dce.checkpoint_id,
                    dce.watch_id,
                    sw.label AS watch_label,
                    sw.url,
                    sw.watch_type,
                    sr.slug AS source_slug,
                    dce.snapshot_id,
                    dce.status_code,
                    dce.error_text,
                    dce.captured_at
                FROM data_checkpoint_entries dce
                JOIN source_watches sw ON sw.id = dce.watch_id
                JOIN source_registry sr ON sr.id = sw.source_id
                WHERE dce.checkpoint_id = ?
                ORDER BY sw.label, dce.watch_id
                """,
                (checkpoint_id,),
            ).fetchall()

    def create_data_checkpoint(
        self,
        label: str,
        note: str | None = None,
        active_only: bool = True,
    ) -> int:
        select_query = """
            SELECT
                id,
                last_snapshot_id,
                last_status_code,
                last_error,
                last_checked_at
            FROM source_watches
        """
        if active_only:
            select_query += " WHERE active = 1"
        select_query += " ORDER BY id"

        captured_at = utc_now_iso()
        with self.session() as conn:
            watch_rows = conn.execute(select_query).fetchall()
            active_watch_row = conn.execute(
                "SELECT COUNT(*) AS value FROM source_watches WHERE active = 1"
            ).fetchone()
            cur = conn.execute(
                """
                INSERT INTO data_checkpoints (
                    label,
                    note,
                    active_watch_count,
                    captured_watch_count
                )
                VALUES (?, ?, ?, ?)
                """,
                (
                    label,
                    note,
                    int(active_watch_row["value"]),
                    len(watch_rows),
                ),
            )
            checkpoint_id = int(cur.lastrowid)
            for row in watch_rows:
                conn.execute(
                    """
                    INSERT INTO data_checkpoint_entries (
                        checkpoint_id,
                        watch_id,
                        snapshot_id,
                        status_code,
                        error_text,
                        captured_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        checkpoint_id,
                        row["id"],
                        row["last_snapshot_id"],
                        row["last_status_code"],
                        row["last_error"],
                        row["last_checked_at"] or captured_at,
                    ),
                )
            return checkpoint_id

    def upsert_team(
        self,
        display_name: str,
        ncaa_team_id: str | None = None,
        school_slug: str | None = None,
        short_name: str | None = None,
        conference: str | None = None,
        division: str = "D1",
        official_site_url: str | None = None,
        ncaa_stats_url: str | None = None,
        active: bool = True,
    ) -> int:
        with self.session() as conn:
            return self._upsert_team_conn(
                conn,
                display_name=display_name,
                ncaa_team_id=ncaa_team_id,
                school_slug=school_slug,
                short_name=short_name,
                conference=conference,
                division=division,
                official_site_url=official_site_url,
                ncaa_stats_url=ncaa_stats_url,
                active=active,
            )

    def upsert_player(
        self,
        full_name: str,
        ncaa_player_id: str | None = None,
        first_name: str | None = None,
        last_name: str | None = None,
        position: str | None = None,
        class_year: str | None = None,
        height_inches: int | None = None,
        weight_lbs: int | None = None,
        hometown: str | None = None,
        official_profile_url: str | None = None,
        active: bool = True,
    ) -> int:
        with self.session() as conn:
            row = self._find_player(conn, ncaa_player_id, full_name)
            if row:
                conn.execute(
                    """
                    UPDATE players
                    SET full_name = ?, first_name = ?, last_name = ?, position = ?, class_year = ?,
                        height_inches = ?, weight_lbs = ?, hometown = ?, official_profile_url = ?,
                        active = ?, updated_at = CURRENT_TIMESTAMP
                    WHERE id = ?
                    """,
                    (
                        full_name,
                        first_name,
                        last_name,
                        position,
                        class_year,
                        height_inches,
                        weight_lbs,
                        hometown,
                        official_profile_url,
                        int(active),
                        row["id"],
                    ),
                )
                return int(row["id"])

            cur = conn.execute(
                """
                INSERT INTO players (
                    ncaa_player_id, full_name, first_name, last_name, position, class_year,
                    height_inches, weight_lbs, hometown, official_profile_url, active
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    ncaa_player_id,
                    full_name,
                    first_name,
                    last_name,
                    position,
                    class_year,
                    height_inches,
                    weight_lbs,
                    hometown,
                    official_profile_url,
                    int(active),
                ),
            )
            return int(cur.lastrowid)

    def upsert_team_season(
        self,
        team_id: int,
        season: int,
        conference: str | None = None,
        head_coach: str | None = None,
        roster_url: str | None = None,
        official_notes_url: str | None = None,
        ncaa_stats_url: str | None = None,
    ) -> int:
        with self.session() as conn:
            conn.execute(
                """
                INSERT INTO team_seasons (
                    team_id, season, conference, head_coach, roster_url,
                    official_notes_url, ncaa_stats_url
                )
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(team_id, season) DO UPDATE SET
                    conference = excluded.conference,
                    head_coach = excluded.head_coach,
                    roster_url = excluded.roster_url,
                    official_notes_url = excluded.official_notes_url,
                    ncaa_stats_url = excluded.ncaa_stats_url
                """,
                (
                    team_id,
                    season,
                    conference,
                    head_coach,
                    roster_url,
                    official_notes_url,
                    ncaa_stats_url,
                ),
            )
            row = conn.execute(
                "SELECT id FROM team_seasons WHERE team_id = ? AND season = ?",
                (team_id, season),
            ).fetchone()
            return int(row["id"])

    def add_roster_member(
        self,
        team_season_id: int,
        player_id: int,
        jersey_number: str | None = None,
        position: str | None = None,
        role: str | None = None,
        active_on_roster: bool = True,
        started_on: str | None = None,
        ended_on: str | None = None,
        source_document_id: int | None = None,
    ) -> int:
        with self.session() as conn:
            conn.execute(
                """
                INSERT INTO roster_memberships (
                    team_season_id, player_id, jersey_number, position, role,
                    active_on_roster, started_on, ended_on, source_document_id
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(team_season_id, player_id) DO UPDATE SET
                    jersey_number = excluded.jersey_number,
                    position = excluded.position,
                    role = excluded.role,
                    active_on_roster = excluded.active_on_roster,
                    started_on = excluded.started_on,
                    ended_on = excluded.ended_on,
                    source_document_id = excluded.source_document_id
                """,
                (
                    team_season_id,
                    player_id,
                    jersey_number,
                    position,
                    role,
                    int(active_on_roster),
                    started_on,
                    ended_on,
                    source_document_id,
                ),
            )
            row = conn.execute(
                """
                SELECT id FROM roster_memberships
                WHERE team_season_id = ? AND player_id = ?
                """,
                (team_season_id, player_id),
            ).fetchone()
            return int(row["id"])

    def upsert_game(
        self,
        season: int,
        ncaa_game_id: str,
        scheduled_at: str | None = None,
        status: str = "scheduled",
        round: str | None = None,
        bracket_region: str | None = None,
        venue: str | None = None,
        city: str | None = None,
        state: str | None = None,
        neutral_site: bool = False,
        home_team_id: int | None = None,
        away_team_id: int | None = None,
        winning_team_id: int | None = None,
        source_document_id: int | None = None,
    ) -> int:
        with self.session() as conn:
            conn.execute(
                """
                INSERT INTO games (
                    ncaa_game_id, season, scheduled_at, status, round, bracket_region,
                    venue, city, state, neutral_site, home_team_id, away_team_id,
                    winning_team_id, source_document_id
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(ncaa_game_id) DO UPDATE SET
                    season = excluded.season,
                    scheduled_at = excluded.scheduled_at,
                    status = excluded.status,
                    round = excluded.round,
                    bracket_region = excluded.bracket_region,
                    venue = excluded.venue,
                    city = excluded.city,
                    state = excluded.state,
                    neutral_site = excluded.neutral_site,
                    home_team_id = excluded.home_team_id,
                    away_team_id = excluded.away_team_id,
                    winning_team_id = excluded.winning_team_id,
                    source_document_id = excluded.source_document_id
                """,
                (
                    ncaa_game_id,
                    season,
                    scheduled_at,
                    status,
                    round,
                    bracket_region,
                    venue,
                    city,
                    state,
                    int(neutral_site),
                    home_team_id,
                    away_team_id,
                    winning_team_id,
                    source_document_id,
                ),
            )
            row = conn.execute(
                "SELECT id FROM games WHERE ncaa_game_id = ?",
                (ncaa_game_id,),
            ).fetchone()
            return int(row["id"])

    def record_team_game_stats(self, game_id: int, team_id: int, stats: dict[str, Any]) -> int:
        values, extras_json = self._split_team_stats(stats)
        with self.session() as conn:
            conn.execute(
                """
                INSERT INTO team_game_stats (
                    game_id, team_id, is_home, is_winner, points, possessions, pace,
                    efg_pct, turnover_pct, offensive_rebound_pct, free_throw_rate,
                    two_point_pct, three_point_pct, three_point_attempt_rate,
                    assist_rate, steal_rate, block_rate, foul_rate, extras_json
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(game_id, team_id) DO UPDATE SET
                    is_home = excluded.is_home,
                    is_winner = excluded.is_winner,
                    points = excluded.points,
                    possessions = excluded.possessions,
                    pace = excluded.pace,
                    efg_pct = excluded.efg_pct,
                    turnover_pct = excluded.turnover_pct,
                    offensive_rebound_pct = excluded.offensive_rebound_pct,
                    free_throw_rate = excluded.free_throw_rate,
                    two_point_pct = excluded.two_point_pct,
                    three_point_pct = excluded.three_point_pct,
                    three_point_attempt_rate = excluded.three_point_attempt_rate,
                    assist_rate = excluded.assist_rate,
                    steal_rate = excluded.steal_rate,
                    block_rate = excluded.block_rate,
                    foul_rate = excluded.foul_rate,
                    extras_json = excluded.extras_json
                """,
                (game_id, team_id, *values, extras_json),
            )
            row = conn.execute(
                "SELECT id FROM team_game_stats WHERE game_id = ? AND team_id = ?",
                (game_id, team_id),
            ).fetchone()
            return int(row["id"])

    def record_player_game_stats(
        self,
        game_id: int,
        team_id: int,
        player_id: int,
        stats: dict[str, Any],
    ) -> int:
        values, extras_json = self._split_player_stats(stats)
        with self.session() as conn:
            conn.execute(
                """
                INSERT INTO player_game_stats (
                    game_id, team_id, player_id, started, availability_status, minutes,
                    points, rebounds, assists, steals, blocks, turnovers, fouls,
                    fg_made, fg_attempts, three_pt_made, three_pt_attempts,
                    ft_made, ft_attempts, extras_json
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(game_id, player_id) DO UPDATE SET
                    team_id = excluded.team_id,
                    started = excluded.started,
                    availability_status = excluded.availability_status,
                    minutes = excluded.minutes,
                    points = excluded.points,
                    rebounds = excluded.rebounds,
                    assists = excluded.assists,
                    steals = excluded.steals,
                    blocks = excluded.blocks,
                    turnovers = excluded.turnovers,
                    fouls = excluded.fouls,
                    fg_made = excluded.fg_made,
                    fg_attempts = excluded.fg_attempts,
                    three_pt_made = excluded.three_pt_made,
                    three_pt_attempts = excluded.three_pt_attempts,
                    ft_made = excluded.ft_made,
                    ft_attempts = excluded.ft_attempts,
                    extras_json = excluded.extras_json
                """,
                (game_id, team_id, player_id, *values, extras_json),
            )
            row = conn.execute(
                "SELECT id FROM player_game_stats WHERE game_id = ? AND player_id = ?",
                (game_id, player_id),
            ).fetchone()
            return int(row["id"])

    def record_availability(
        self,
        player_id: int,
        team_id: int,
        report_date: str,
        status: str,
        game_id: int | None = None,
        detail: str | None = None,
        expected_minutes: int | None = None,
        confidence: float = 1.0,
        source_document_id: int | None = None,
        is_official: bool = True,
    ) -> int:
        with self.session() as conn:
            conn.execute(
                """
                INSERT INTO availability_reports (
                    player_id, team_id, game_id, report_date, status, detail,
                    expected_minutes, confidence, source_document_id, is_official
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(player_id, team_id, game_id, report_date, status, source_document_id)
                DO UPDATE SET
                    detail = excluded.detail,
                    expected_minutes = excluded.expected_minutes,
                    confidence = excluded.confidence,
                    is_official = excluded.is_official
                """,
                (
                    player_id,
                    team_id,
                    game_id,
                    report_date,
                    status,
                    detail,
                    expected_minutes,
                    confidence,
                    source_document_id,
                    int(is_official),
                ),
            )
            row = conn.execute(
                """
                SELECT id FROM availability_reports
                WHERE player_id = ? AND team_id = ? AND game_id IS ?
                  AND report_date = ? AND status = ? AND source_document_id IS ?
                """,
                (player_id, team_id, game_id, report_date, status, source_document_id),
            ).fetchone()
            return int(row["id"])

    def record_derived_snapshot(
        self,
        entity_type: str,
        entity_id: int,
        season: int,
        as_of_date: str,
        feature_set: str,
        values: dict[str, Any],
        source_basis: list[int] | None = None,
    ) -> int:
        with self.session() as conn:
            conn.execute(
                """
                INSERT INTO derived_feature_snapshots (
                    entity_type, entity_id, season, as_of_date, feature_set,
                    values_json, source_basis_json
                )
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(entity_type, entity_id, season, as_of_date, feature_set)
                DO UPDATE SET
                    values_json = excluded.values_json,
                    source_basis_json = excluded.source_basis_json
                """,
                (
                    entity_type,
                    entity_id,
                    season,
                    as_of_date,
                    feature_set,
                    json.dumps(values, sort_keys=True),
                    json.dumps(source_basis or []),
                ),
            )
            row = conn.execute(
                """
                SELECT id FROM derived_feature_snapshots
                WHERE entity_type = ? AND entity_id = ? AND season = ?
                  AND as_of_date = ? AND feature_set = ?
                """,
                (entity_type, entity_id, season, as_of_date, feature_set),
            ).fetchone()
            return int(row["id"])

    def record_source_watch_run(
        self,
        watch_id: int,
        outcome: str,
        started_at: str,
        finished_at: str,
        status_code: int | None = None,
        snapshot_id: int | None = None,
        checksum_sha256: str | None = None,
        error_text: str | None = None,
    ) -> int:
        with self.session() as conn:
            cur = conn.execute(
                """
                INSERT INTO source_watch_runs (
                    watch_id, started_at, finished_at, outcome, status_code, snapshot_id,
                    checksum_sha256, error_text
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    watch_id,
                    started_at,
                    finished_at,
                    outcome,
                    status_code,
                    snapshot_id,
                    checksum_sha256,
                    error_text,
                ),
            )
            conn.execute(
                """
                UPDATE source_watches
                SET last_snapshot_id = COALESCE(?, last_snapshot_id),
                    last_checked_at = ?,
                    last_changed_at = CASE
                        WHEN ? = 'updated' THEN ?
                        ELSE last_changed_at
                    END,
                    last_status_code = ?,
                    last_error = ?,
                    updated_at = CURRENT_TIMESTAMP
                WHERE id = ?
                """,
                (
                    snapshot_id,
                    finished_at,
                    outcome,
                    finished_at,
                    status_code,
                    error_text,
                    watch_id,
                ),
            )
            return int(cur.lastrowid)

    def replace_tournament_bracket(
        self,
        season: int,
        ncaa_season_year: int,
        payload: dict[str, Any],
        source_document_id: int | None = None,
        official_bracket_url: str | None = None,
    ) -> int:
        data = payload.get("data", {})
        contests = data.get("mmlContests", [])
        tournament = data.get("mmlTournament", {})
        if not isinstance(contests, list):
            raise ValueError("Expected 'data.mmlContests' to be a list.")
        if isinstance(tournament, list):
            tournament = tournament[0] if tournament else {}
        if tournament and not isinstance(tournament, dict):
            raise ValueError("Expected 'data.mmlTournament' to be an object or a one-item list.")

        with self.session() as conn:
            tournament_id = self._upsert_tournament_conn(
                conn,
                slug=f"ncaa-mens-d1-{season}",
                season=season,
                ncaa_season_year=ncaa_season_year,
                title="NCAA Division I Men's Basketball Tournament",
                official_bracket_url=official_bracket_url,
            )

            conn.execute("DELETE FROM tournament_games WHERE tournament_id = ?", (tournament_id,))
            conn.execute("DELETE FROM tournament_rounds WHERE tournament_id = ?", (tournament_id,))
            conn.execute("DELETE FROM tournament_regions WHERE tournament_id = ?", (tournament_id,))

            round_rows = tournament.get("rounds", []) if isinstance(tournament, dict) else []
            rounds_by_number: dict[int, int] = {}
            seen_rounds: set[int] = set()
            for contest in contests:
                round_info = contest.get("round", {})
                round_number = int(round_info.get("roundNumber", 0) or 0)
                if round_number:
                    seen_rounds.add(round_number)
            if not isinstance(round_rows, list):
                round_rows = []
            if not round_rows:
                round_rows = [
                    {
                        "roundNumber": number,
                        "title": f"Round {number}",
                        "subtitle": None,
                        "label": None,
                    }
                    for number in sorted(seen_rounds)
                ]
            for round_info in round_rows:
                round_number = int(round_info.get("roundNumber", 0) or 0)
                if not round_number:
                    continue
                conn.execute(
                    """
                    INSERT INTO tournament_rounds (
                        tournament_id, round_number, title, subtitle, label
                    )
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (
                        tournament_id,
                        round_number,
                        _decode_feed_text(round_info.get("title")) or f"Round {round_number}",
                        _decode_feed_text(round_info.get("subtitle")),
                        _decode_feed_text(round_info.get("label")),
                    ),
                )
                round_id = int(conn.execute("SELECT last_insert_rowid()").fetchone()[0])
                rounds_by_number[round_number] = round_id

            regions_by_position: dict[str, int] = {}
            region_candidates: dict[str, dict[str, Any]] = {}
            if isinstance(tournament, dict):
                for region in tournament.get("regions", []) or []:
                    position = str(region.get("position", "")).strip()
                    if position:
                        region_candidates[position] = dict(region)
            for contest in contests:
                region = contest.get("region", {})
                position = str(region.get("position", "")).strip()
                if position:
                    region_candidates.setdefault(position, {}).update(region)

            for position, region in sorted(region_candidates.items()):
                conn.execute(
                    """
                    INSERT INTO tournament_regions (
                        tournament_id, section_id, position, title, abbreviation
                    )
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (
                        tournament_id,
                        region.get("sectionId"),
                        position,
                        (_decode_feed_text(region.get("title")) or "").strip() or None,
                        (_decode_feed_text(region.get("abbreviation")) or "").strip() or None,
                    ),
                )
                region_id = int(conn.execute("SELECT last_insert_rowid()").fetchone()[0])
                regions_by_position[position] = region_id

            for contest in contests:
                round_info = contest.get("round", {})
                region = contest.get("region", {})
                round_number = int(round_info.get("roundNumber", 0) or 0)
                round_id = rounds_by_number.get(round_number)
                if not round_id:
                    continue
                region_position = str(region.get("position", "")).strip()
                region_id = regions_by_position.get(region_position)
                cur = conn.execute(
                    """
                    INSERT INTO tournament_games (
                        tournament_id, round_id, region_id, bracket_id, contest_id,
                        championship_id, start_date, start_time_epoch, has_start_time,
                        game_state, game_state_code, gamestate_display,
                        status_code_display, current_period, contest_clock, period,
                        victor_game_position, victor_bracket_id, broadcaster_id,
                        broadcaster_name,
                        venue_id, venue_name, winner_of_json, source_document_id
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        tournament_id,
                        round_id,
                        region_id,
                        contest.get("bracketId"),
                        contest.get("contestId"),
                        contest.get("championshipId"),
                        contest.get("startDate"),
                        contest.get("startTimeEpoch"),
                        int(bool(contest.get("hasStartTime"))),
                        contest.get("gameState"),
                        contest.get("gameStateCode"),
                        contest.get("gamestateDisplay"),
                        contest.get("statusCodeDisplay"),
                        contest.get("currentPeriod"),
                        contest.get("contestClock"),
                        contest.get("period"),
                        contest.get("victorGamePosition"),
                        contest.get("victorBracketPositionId"),
                        (contest.get("broadcaster") or {}).get("id"),
                        _decode_feed_text((contest.get("broadcaster") or {}).get("name")),
                        (contest.get("location") or {}).get("id"),
                        _decode_feed_text((contest.get("location") or {}).get("venue")),
                        json.dumps(contest.get("winnerOf", []), sort_keys=True),
                        source_document_id,
                    ),
                )
                game_id = int(cur.lastrowid)
                for slot_number, team in enumerate(contest.get("teams", [])[:2], start=1):
                    ncaa_team_id = team.get("ncaaOrgId")
                    display_name = (
                        _decode_feed_text(team.get("nameShort"))
                        or _decode_feed_text(team.get("nickname"))
                        or _decode_feed_text(team.get("seoname"))
                    )
                    team_id = None
                    if ncaa_team_id is not None and display_name:
                        team_id = self._upsert_team_conn(
                            conn,
                            display_name=display_name,
                            ncaa_team_id=str(ncaa_team_id),
                            school_slug=team.get("seoname"),
                            short_name=team.get("nameShort"),
                        )
                    conn.execute(
                        """
                        INSERT INTO tournament_game_teams (
                            tournament_game_id, slot_number, team_id, ncaa_team_id, display_name,
                            short_name, seo_name, nickname, seed, color, wins, losses, score,
                            is_top, is_home, is_winner
                        )
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            game_id,
                            slot_number,
                            team_id,
                            str(ncaa_team_id) if ncaa_team_id is not None else None,
                            display_name,
                            _decode_feed_text(team.get("nameShort")),
                            _decode_feed_text(team.get("seoname")),
                            _decode_feed_text(team.get("nickname")),
                            team.get("seed"),
                            team.get("color"),
                            team.get("wins"),
                            team.get("losses"),
                            team.get("score"),
                            int(bool(team.get("isTop"))),
                            int(bool(team.get("isHome"))),
                            int(bool(team.get("isWinner"))),
                        ),
                    )

            return tournament_id

    def replace_tournament_team_stats(
        self,
        season: int,
        payload: dict[str, Any],
        source_document_id: int | None = None,
        team_stats_url: str | None = None,
    ) -> int:
        teams = payload.get("tournamentTeams", [])
        last_updated = payload.get("lastUpdated")
        if not isinstance(teams, list):
            raise ValueError("Expected 'tournamentTeams' to be a list.")

        with self.session() as conn:
            tournament_id = self._upsert_tournament_conn(
                conn,
                slug=f"ncaa-mens-d1-{season}",
                season=season,
                ncaa_season_year=season - 1,
                title="NCAA Division I Men's Basketball Tournament",
                team_stats_url=team_stats_url,
            )
            conn.execute(
                "DELETE FROM team_stat_snapshots WHERE tournament_id = ?",
                (tournament_id,),
            )

            for team_stats in teams:
                ncaa_team_id = team_stats.get("team_id")
                display_name = (
                    _decode_feed_text(team_stats.get("market"))
                    or f"NCAA Team {ncaa_team_id}"
                )
                team_id = self._upsert_team_conn(
                    conn,
                    display_name=display_name,
                    ncaa_team_id=str(ncaa_team_id),
                    short_name=_decode_feed_text(team_stats.get("market")),
                )
                conn.execute(
                    """
                    INSERT INTO team_stat_snapshots (
                        tournament_id, team_id, season, as_of_date, source_document_id,
                        metric_set, seed, market, netranking, awp, sos, values_json
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        tournament_id,
                        team_id,
                        season,
                        last_updated or utc_now_iso(),
                        source_document_id,
                        "ncaa_tournament_team_stats",
                        team_stats.get("seed"),
                        _decode_feed_text(team_stats.get("market")),
                        team_stats.get("netranking"),
                        team_stats.get("awp"),
                        team_stats.get("sos"),
                        json.dumps(team_stats, sort_keys=True),
                    ),
                )

            return tournament_id

    def _normalize_html_entities(self, conn: sqlite3.Connection) -> None:
        self._normalize_text_columns_conn(
            conn,
            table="tournament_rounds",
            id_column="id",
            columns=("title", "subtitle", "label"),
        )
        self._normalize_text_columns_conn(
            conn,
            table="tournament_regions",
            id_column="id",
            columns=("title", "abbreviation"),
        )
        self._normalize_text_columns_conn(
            conn,
            table="tournament_games",
            id_column="id",
            columns=(
                "gamestate_display",
                "status_code_display",
                "current_period",
                "contest_clock",
                "broadcaster_name",
                "venue_name",
            ),
        )
        self._normalize_text_columns_conn(
            conn,
            table="tournament_game_teams",
            id_column="id",
            columns=("display_name", "short_name", "seo_name", "nickname"),
        )
        self._normalize_text_columns_conn(
            conn,
            table="teams",
            id_column="id",
            columns=("display_name", "school_slug", "short_name", "conference"),
        )
        self._normalize_text_columns_conn(
            conn,
            table="team_stat_snapshots",
            id_column="id",
            columns=("market",),
        )

    def _normalize_text_columns_conn(
        self,
        conn: sqlite3.Connection,
        *,
        table: str,
        id_column: str,
        columns: tuple[str, ...],
    ) -> None:
        where_clause = " OR ".join(f"{column} LIKE '%&%'" for column in columns)
        rows = conn.execute(
            f"SELECT {id_column}, {', '.join(columns)} FROM {table} WHERE {where_clause}"
        ).fetchall()
        for row in rows:
            updates: dict[str, str] = {}
            for column in columns:
                value = row[column]
                if not isinstance(value, str):
                    continue
                decoded = unescape(value)
                if decoded != value:
                    updates[column] = decoded
            if not updates:
                continue
            assignments = ", ".join(f"{column} = ?" for column in updates)
            conn.execute(
                f"UPDATE {table} SET {assignments} WHERE {id_column} = ?",
                (*updates.values(), row[id_column]),
            )

    def fetch_snapshot(
        self,
        source_slug: str,
        url: str,
        title: str | None = None,
        season: int | None = None,
        team_id: int | None = None,
        conference_code: str | None = None,
        parser_hint: str | None = None,
        published_at: str | None = None,
        timeout: int = 30,
    ) -> SnapshotRecord:
        source = self._get_source(source_slug)
        self._assert_allowed_host(source, url)

        request = urllib.request.Request(url, headers={"User-Agent": "official-cbb-data/0.1"})
        with urllib.request.urlopen(request, timeout=timeout) as response:
            content = response.read()
            content_type = response.headers.get_content_type()

        return self._store_snapshot_bytes(
            source=source,
            url=url,
            content=content,
            content_type=content_type,
            title=title,
            season=season,
            team_id=team_id,
            conference_code=conference_code,
            parser_hint=parser_hint,
            published_at=published_at,
        )

    def store_snapshot_content(
        self,
        source_slug: str,
        url: str,
        content: bytes,
        content_type: str,
        title: str | None = None,
        season: int | None = None,
        team_id: int | None = None,
        conference_code: str | None = None,
        parser_hint: str | None = None,
        published_at: str | None = None,
    ) -> SnapshotRecord:
        source = self._get_source(source_slug)
        self._assert_allowed_host(source, url)
        return self._store_snapshot_bytes(
            source=source,
            url=url,
            content=content,
            content_type=content_type,
            title=title,
            season=season,
            team_id=team_id,
            conference_code=conference_code,
            parser_hint=parser_hint,
            published_at=published_at,
        )

    def ingest_file_snapshot(
        self,
        source_slug: str,
        path: str | Path,
        url: str,
        title: str | None = None,
        season: int | None = None,
        team_id: int | None = None,
        conference_code: str | None = None,
        parser_hint: str | None = None,
        published_at: str | None = None,
    ) -> SnapshotRecord:
        source = self._get_source(source_slug)
        self._assert_allowed_host(source, url)

        file_path = Path(path)
        content = file_path.read_bytes()
        content_type, _ = mimetypes.guess_type(file_path.name)
        return self._store_snapshot_bytes(
            source=source,
            url=url,
            content=content,
            content_type=content_type or "application/octet-stream",
            title=title,
            season=season,
            team_id=team_id,
            conference_code=conference_code,
            parser_hint=parser_hint,
            published_at=published_at,
        )

    def _store_snapshot_bytes(
        self,
        source: sqlite3.Row,
        url: str,
        content: bytes,
        content_type: str,
        title: str | None,
        season: int | None,
        team_id: int | None,
        conference_code: str | None,
        parser_hint: str | None,
        published_at: str | None,
    ) -> SnapshotRecord:
        checksum = hashlib.sha256(content).hexdigest()
        fetched_at = utc_now_iso()

        with self.session() as conn:
            existing = conn.execute(
                """
                SELECT ds.id, sr.slug AS source_slug, ds.url, ds.checksum_sha256,
                       ds.storage_path, ds.fetched_at
                FROM document_snapshots ds
                JOIN source_registry sr ON sr.id = ds.source_id
                WHERE ds.source_id = ? AND ds.url = ? AND ds.checksum_sha256 = ?
                """,
                (source["id"], url, checksum),
            ).fetchone()
            if existing:
                return SnapshotRecord(
                    id=int(existing["id"]),
                    source_slug=str(existing["source_slug"]),
                    url=str(existing["url"]),
                    checksum_sha256=str(existing["checksum_sha256"]),
                    storage_path=str(existing["storage_path"]),
                    fetched_at=str(existing["fetched_at"]),
                )

            storage_path = self._write_snapshot_file(
                source_slug=str(source["slug"]),
                url=url,
                content=content,
                checksum=checksum,
                content_type=content_type,
            )
            cur = conn.execute(
                """
                INSERT INTO document_snapshots (
                    source_id, team_id, season, conference_code, url, title, published_at,
                    fetched_at, content_type, checksum_sha256, storage_path, parser_hint
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    source["id"],
                    team_id,
                    season,
                    conference_code,
                    url,
                    title,
                    published_at,
                    fetched_at,
                    content_type,
                    checksum,
                    str(storage_path),
                    parser_hint,
                ),
            )
            return SnapshotRecord(
                id=int(cur.lastrowid),
                source_slug=str(source["slug"]),
                url=url,
                checksum_sha256=checksum,
                storage_path=str(storage_path),
                fetched_at=fetched_at,
            )

    def _write_snapshot_file(
        self,
        source_slug: str,
        url: str,
        content: bytes,
        checksum: str,
        content_type: str,
    ) -> Path:
        parsed = urllib.parse.urlparse(url)
        stamp = datetime.now(timezone.utc)
        folder = (
            self.snapshots_dir
            / source_slug
            / f"{stamp.year:04d}"
            / f"{stamp.month:02d}"
            / f"{stamp.day:02d}"
        )
        folder.mkdir(parents=True, exist_ok=True)
        safe_name = self._slugify_path(parsed.path)
        extension = self._guess_extension(content_type, parsed.path)
        url_hash = hashlib.sha256(url.encode("utf-8")).hexdigest()[:8]
        target = folder / f"{safe_name}-{url_hash}-{checksum[:12]}{extension}.gz"
        with gzip.open(target, "wb") as handle:
            handle.write(content)
        return target

    def _guess_extension(self, content_type: str, path: str) -> str:
        if content_type == "text/html":
            return ".html"
        if content_type == "application/pdf":
            return ".pdf"
        guessed = mimetypes.guess_extension(content_type)
        if guessed:
            return guessed
        suffix = Path(path).suffix
        return suffix if suffix else ".bin"

    def _slugify_path(self, path: str) -> str:
        raw = Path(path).stem.strip().lower()
        if not raw:
            return "snapshot"
        cleaned = "".join(char if char.isalnum() else "-" for char in raw).strip("-")
        while "--" in cleaned:
            cleaned = cleaned.replace("--", "-")
        return cleaned or "snapshot"

    def _get_source(self, slug: str) -> sqlite3.Row:
        with self.session() as conn:
            row = conn.execute(
                "SELECT * FROM source_registry WHERE slug = ?",
                (slug,),
            ).fetchone()
        if not row:
            raise ValueError(f"Source '{slug}' is not registered.")
        return row

    def get_source_for_url(self, url: str) -> sqlite3.Row | None:
        hostname = urllib.parse.urlparse(url).hostname
        if not hostname:
            return None
        normalized_host = hostname.lower()
        with self.session() as conn:
            rows = conn.execute("SELECT * FROM source_registry").fetchall()
        for row in rows:
            allowed_hosts = json.loads(row["allowed_hosts_json"])
            for allowed in allowed_hosts:
                allowed_host = allowed.lower()
                if normalized_host == allowed_host or normalized_host.endswith("." + allowed_host):
                    return row
        return None

    def _assert_allowed_host(self, source: sqlite3.Row, url: str) -> None:
        allowed_hosts = json.loads(source["allowed_hosts_json"])
        if not allowed_hosts:
            raise ValueError(
                f"Source '{source['slug']}' has no allowed hosts configured. "
                "Register it with the official domain first."
            )

        hostname = urllib.parse.urlparse(url).hostname
        if not hostname:
            raise ValueError(f"URL '{url}' does not contain a valid host.")

        normalized_host = hostname.lower()
        for allowed in allowed_hosts:
            allowed_host = allowed.lower()
            if normalized_host == allowed_host or normalized_host.endswith("." + allowed_host):
                return
        raise ValueError(
            f"URL host '{normalized_host}' is not allowed for source '{source['slug']}'."
        )

    def _upsert_team_conn(
        self,
        conn: sqlite3.Connection,
        display_name: str,
        ncaa_team_id: str | None = None,
        school_slug: str | None = None,
        short_name: str | None = None,
        conference: str | None = None,
        division: str = "D1",
        official_site_url: str | None = None,
        ncaa_stats_url: str | None = None,
        active: bool = True,
    ) -> int:
        row = self._find_team(conn, ncaa_team_id, school_slug, display_name)
        if row:
            conn.execute(
                """
                UPDATE teams
                SET ncaa_team_id = COALESCE(?, ncaa_team_id),
                    school_slug = COALESCE(?, school_slug),
                    display_name = ?, short_name = COALESCE(?, short_name),
                    conference = COALESCE(?, conference), division = ?,
                    official_site_url = COALESCE(?, official_site_url),
                    ncaa_stats_url = COALESCE(?, ncaa_stats_url), active = ?,
                    updated_at = CURRENT_TIMESTAMP
                WHERE id = ?
                """,
                (
                    ncaa_team_id,
                    school_slug,
                    display_name,
                    short_name,
                    conference,
                    division,
                    official_site_url,
                    ncaa_stats_url,
                    int(active),
                    row["id"],
                ),
            )
            return int(row["id"])

        cur = conn.execute(
            """
            INSERT INTO teams (
                ncaa_team_id, school_slug, display_name, short_name, conference,
                division, official_site_url, ncaa_stats_url, active
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                ncaa_team_id,
                school_slug,
                display_name,
                short_name,
                conference,
                division,
                official_site_url,
                ncaa_stats_url,
                int(active),
            ),
        )
        return int(cur.lastrowid)

    def _upsert_tournament_conn(
        self,
        conn: sqlite3.Connection,
        slug: str,
        season: int,
        title: str,
        ncaa_season_year: int | None = None,
        division: str = "D1",
        gender: str = "men",
        official_bracket_url: str | None = None,
        team_stats_url: str | None = None,
    ) -> int:
        conn.execute(
            """
            INSERT INTO tournaments (
                slug, season, ncaa_season_year, title, division, gender,
                official_bracket_url, team_stats_url
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(slug) DO UPDATE SET
                season = excluded.season,
                ncaa_season_year = COALESCE(
                    excluded.ncaa_season_year,
                    tournaments.ncaa_season_year
                ),
                title = excluded.title,
                division = excluded.division,
                gender = excluded.gender,
                official_bracket_url = COALESCE(
                    excluded.official_bracket_url,
                    tournaments.official_bracket_url
                ),
                team_stats_url = COALESCE(excluded.team_stats_url, tournaments.team_stats_url),
                updated_at = CURRENT_TIMESTAMP
            """,
            (
                slug,
                season,
                ncaa_season_year,
                title,
                division,
                gender,
                official_bracket_url,
                team_stats_url,
            ),
        )
        row = conn.execute("SELECT id FROM tournaments WHERE slug = ?", (slug,)).fetchone()
        if not row:
            raise ValueError(f"Unable to resolve tournament '{slug}'.")
        return int(row["id"])

    def _find_team(
        self,
        conn: sqlite3.Connection,
        ncaa_team_id: str | None,
        school_slug: str | None,
        display_name: str,
    ) -> sqlite3.Row | None:
        if ncaa_team_id:
            row = conn.execute(
                "SELECT id FROM teams WHERE ncaa_team_id = ?",
                (ncaa_team_id,),
            ).fetchone()
            if row:
                return row
        if school_slug:
            row = conn.execute(
                "SELECT id FROM teams WHERE school_slug = ?",
                (school_slug,),
            ).fetchone()
            if row:
                return row
        return conn.execute(
            "SELECT id FROM teams WHERE display_name = ?",
            (display_name,),
        ).fetchone()

    def _find_player(
        self,
        conn: sqlite3.Connection,
        ncaa_player_id: str | None,
        full_name: str,
    ) -> sqlite3.Row | None:
        if ncaa_player_id:
            row = conn.execute(
                "SELECT id FROM players WHERE ncaa_player_id = ?",
                (ncaa_player_id,),
            ).fetchone()
            if row:
                return row
        return conn.execute(
            "SELECT id FROM players WHERE full_name = ?",
            (full_name,),
        ).fetchone()

    def _split_team_stats(self, stats: dict[str, Any]) -> tuple[list[Any], str]:
        ordered = [
            "is_home",
            "is_winner",
            "points",
            "possessions",
            "pace",
            "efg_pct",
            "turnover_pct",
            "offensive_rebound_pct",
            "free_throw_rate",
            "two_point_pct",
            "three_point_pct",
            "three_point_attempt_rate",
            "assist_rate",
            "steal_rate",
            "block_rate",
            "foul_rate",
        ]
        defaults = {"is_home": 0}
        extras = {key: value for key, value in stats.items() if key not in ordered}
        values = [stats.get(key, defaults.get(key)) for key in ordered]
        return values, json.dumps(extras, sort_keys=True)

    def _split_player_stats(self, stats: dict[str, Any]) -> tuple[list[Any], str]:
        ordered = [
            "started",
            "availability_status",
            "minutes",
            "points",
            "rebounds",
            "assists",
            "steals",
            "blocks",
            "turnovers",
            "fouls",
            "fg_made",
            "fg_attempts",
            "three_pt_made",
            "three_pt_attempts",
            "ft_made",
            "ft_attempts",
        ]
        defaults = {"started": 0}
        extras = {key: value for key, value in stats.items() if key not in ordered}
        values = [stats.get(key, defaults.get(key)) for key in ordered]
        return values, json.dumps(extras, sort_keys=True)

    def _migrate_source_registry_authority_levels(
        self,
        conn: sqlite3.Connection,
    ) -> None:
        row = conn.execute(
            """
            SELECT sql
            FROM sqlite_master
            WHERE type = 'table' AND name = 'source_registry'
            """
        ).fetchone()
        if row is None:
            return
        create_sql = str(row["sql"] or "")
        if "'media'" in create_sql:
            return

        conn.execute("PRAGMA foreign_keys = OFF")
        try:
            conn.execute("ALTER TABLE source_registry RENAME TO source_registry_legacy")
            conn.execute(
                """
                CREATE TABLE source_registry (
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
                )
                """
            )
            conn.execute(
                """
                INSERT INTO source_registry (
                    id,
                    slug,
                    authority_level,
                    name,
                    base_url,
                    allowed_hosts_json,
                    notes,
                    created_at
                )
                SELECT
                    id,
                    slug,
                    authority_level,
                    name,
                    base_url,
                    allowed_hosts_json,
                    notes,
                    created_at
                FROM source_registry_legacy
                """
            )
            conn.execute("DROP TABLE source_registry_legacy")
        finally:
            conn.execute("PRAGMA foreign_keys = ON")

    def _ensure_performance_indexes(self, conn: sqlite3.Connection) -> None:
        conn.executescript(
            """
            CREATE INDEX IF NOT EXISTS idx_bracket_prediction_runs_season_id
                ON bracket_prediction_runs (season, id DESC);
            CREATE INDEX IF NOT EXISTS idx_bracket_prediction_matchups_latest_lookup
                ON bracket_prediction_matchups (
                    tournament_game_id,
                    state_is_official,
                    run_id DESC
                );
            CREATE INDEX IF NOT EXISTS idx_derived_feature_snapshots_latest_lookup
                ON derived_feature_snapshots (
                    season,
                    feature_set,
                    entity_type,
                    entity_id,
                    as_of_date DESC
                );
            """
        )

    def _repair_remaining_legacy_foreign_keys(self, conn: sqlite3.Connection) -> None:
        table_rows = conn.execute(
            """
            SELECT name, sql
            FROM sqlite_master
            WHERE type = 'table'
              AND name NOT LIKE 'sqlite_%'
              AND sql IS NOT NULL
            """
        ).fetchall()
        tables_to_rebuild = [
            (str(row["name"]), str(row["sql"] or ""))
            for row in table_rows
            if any(
                legacy_name in str(row["sql"] or "")
                for legacy_name in self.LEGACY_FOREIGN_KEY_REPLACEMENTS
            )
        ]
        if not tables_to_rebuild:
            return

        conn.execute("PRAGMA foreign_keys = OFF")
        try:
            for table_name, create_sql in sorted(
                tables_to_rebuild,
                key=lambda item: (
                    self.LEGACY_FOREIGN_KEY_REBUILD_ORDER.get(item[0], 1000),
                    item[0],
                ),
            ):
                index_rows = conn.execute(
                    """
                    SELECT sql
                    FROM sqlite_master
                    WHERE type = 'index'
                      AND tbl_name = ?
                      AND sql IS NOT NULL
                    """,
                    (table_name,),
                ).fetchall()
                temp_name = f"{table_name}__legacy_repair"
                conn.execute(f'ALTER TABLE "{table_name}" RENAME TO "{temp_name}"')
                conn.execute(self._replace_legacy_foreign_key_names(create_sql))
                column_rows = conn.execute(f'PRAGMA table_info("{temp_name}")').fetchall()
                column_names = [str(row[1]) for row in column_rows]
                columns_sql = ", ".join(f'"{name}"' for name in column_names)
                conn.execute(
                    f'INSERT INTO "{table_name}" ({columns_sql}) '
                    f'SELECT {columns_sql} FROM "{temp_name}"'
                )
                conn.execute(f'DROP TABLE "{temp_name}"')
                for index_row in index_rows:
                    index_sql = self._replace_legacy_foreign_key_names(str(index_row["sql"] or ""))
                    if index_sql:
                        conn.execute(index_sql)
        finally:
            conn.execute("PRAGMA foreign_keys = ON")

    def _replace_legacy_foreign_key_names(self, sql: str) -> str:
        updated_sql = sql
        for legacy_name, current_name in self.LEGACY_FOREIGN_KEY_REPLACEMENTS.items():
            updated_sql = updated_sql.replace(f'"{legacy_name}"', current_name)
            updated_sql = updated_sql.replace(legacy_name, current_name)
        return updated_sql

    def _repair_legacy_source_registry_foreign_keys(
        self,
        conn: sqlite3.Connection,
    ) -> None:
        table_sql = {
            row["name"]: str(row["sql"] or "")
            for row in conn.execute(
                """
                SELECT name, sql
                FROM sqlite_master
                WHERE type = 'table'
                  AND name IN (
                      'document_snapshots',
                      'source_watches',
                      'source_watch_runs',
                      'data_checkpoint_entries'
                  )
                """
            ).fetchall()
        }
        tables_to_rebuild = [
            table_name
            for table_name, create_sql in table_sql.items()
            if (
                "source_registry_legacy" in create_sql
                or "source_watches_legacy_fk" in create_sql
                or "document_snapshots_legacy_fk" in create_sql
            )
        ]
        if not tables_to_rebuild:
            return
        if (
            "source_watch_runs" in table_sql
            and "source_watch_runs" not in tables_to_rebuild
            and (
                "document_snapshots" in tables_to_rebuild
                or "source_watches" in tables_to_rebuild
            )
        ):
            tables_to_rebuild.append("source_watch_runs")
        if (
            "data_checkpoint_entries" in table_sql
            and "data_checkpoint_entries" not in tables_to_rebuild
            and (
                "document_snapshots" in tables_to_rebuild
                or "source_watches" in tables_to_rebuild
            )
        ):
            tables_to_rebuild.append("data_checkpoint_entries")

        conn.execute("PRAGMA foreign_keys = OFF")
        try:
            if "document_snapshots" in tables_to_rebuild:
                conn.execute(
                    "ALTER TABLE document_snapshots RENAME TO document_snapshots_legacy_fk"
                )
                conn.execute(
                    """
                    CREATE TABLE document_snapshots (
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
                    )
                    """
                )
                conn.execute(
                    """
                    INSERT INTO document_snapshots (
                        id,
                        source_id,
                        team_id,
                        season,
                        conference_code,
                        url,
                        title,
                        published_at,
                        fetched_at,
                        content_type,
                        checksum_sha256,
                        storage_path,
                        parser_hint,
                        is_official
                    )
                    SELECT
                        id,
                        source_id,
                        team_id,
                        season,
                        conference_code,
                        url,
                        title,
                        published_at,
                        fetched_at,
                        content_type,
                        checksum_sha256,
                        storage_path,
                        parser_hint,
                        is_official
                    FROM document_snapshots_legacy_fk
                    """
                )
                conn.execute("DROP TABLE document_snapshots_legacy_fk")
                conn.execute(
                    """
                    CREATE INDEX idx_document_snapshots_source_id
                        ON document_snapshots (source_id)
                    """
                )
                conn.execute(
                    """
                    CREATE INDEX idx_document_snapshots_team_id
                        ON document_snapshots (team_id)
                    """
                )

            if "source_watches" in tables_to_rebuild:
                conn.execute("ALTER TABLE source_watches RENAME TO source_watches_legacy_fk")
                conn.execute(
                    """
                    CREATE TABLE source_watches (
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
                    )
                    """
                )
                conn.execute(
                    """
                    INSERT INTO source_watches (
                        id,
                        source_id,
                        team_id,
                        season,
                        conference_code,
                        label,
                        url,
                        watch_type,
                        parser_hint,
                        poll_interval_minutes,
                        active,
                        last_snapshot_id,
                        last_checked_at,
                        last_changed_at,
                        last_status_code,
                        last_error,
                        created_at,
                        updated_at
                    )
                    SELECT
                        id,
                        source_id,
                        team_id,
                        season,
                        conference_code,
                        label,
                        url,
                        watch_type,
                        parser_hint,
                        poll_interval_minutes,
                        active,
                        last_snapshot_id,
                        last_checked_at,
                        last_changed_at,
                        last_status_code,
                        last_error,
                        created_at,
                        updated_at
                    FROM source_watches_legacy_fk
                    """
                )
                conn.execute("DROP TABLE source_watches_legacy_fk")
                conn.execute(
                    """
                    CREATE INDEX idx_source_watches_active
                        ON source_watches (active, last_checked_at)
                    """
                )

            if "source_watch_runs" in tables_to_rebuild:
                conn.execute("ALTER TABLE source_watch_runs RENAME TO source_watch_runs_legacy_fk")
                conn.execute(
                    """
                    CREATE TABLE source_watch_runs (
                        id INTEGER PRIMARY KEY,
                        watch_id INTEGER NOT NULL REFERENCES source_watches(id) ON DELETE CASCADE,
                        started_at TEXT NOT NULL,
                        finished_at TEXT,
                        outcome TEXT NOT NULL CHECK (outcome IN ('updated', 'unchanged', 'error')),
                        status_code INTEGER,
                        snapshot_id INTEGER REFERENCES document_snapshots(id),
                        checksum_sha256 TEXT,
                        error_text TEXT
                    )
                    """
                )
                conn.execute(
                    """
                    INSERT INTO source_watch_runs (
                        id,
                        watch_id,
                        started_at,
                        finished_at,
                        outcome,
                        status_code,
                        snapshot_id,
                        checksum_sha256,
                        error_text
                    )
                    SELECT
                        id,
                        watch_id,
                        started_at,
                        finished_at,
                        outcome,
                        status_code,
                        snapshot_id,
                        checksum_sha256,
                        error_text
                    FROM source_watch_runs_legacy_fk
                    """
                )
                conn.execute("DROP TABLE source_watch_runs_legacy_fk")
                conn.execute(
                    """
                    CREATE INDEX idx_source_watch_runs_watch_id
                        ON source_watch_runs (watch_id, started_at)
                    """
                )

            if "data_checkpoint_entries" in tables_to_rebuild:
                conn.execute(
                    (
                        "ALTER TABLE data_checkpoint_entries "
                        "RENAME TO data_checkpoint_entries_legacy_fk"
                    )
                )
                conn.execute(
                    """
                    CREATE TABLE data_checkpoint_entries (
                        id INTEGER PRIMARY KEY,
                        checkpoint_id INTEGER NOT NULL
                            REFERENCES data_checkpoints(id) ON DELETE CASCADE,
                        watch_id INTEGER NOT NULL REFERENCES source_watches(id) ON DELETE CASCADE,
                        snapshot_id INTEGER REFERENCES document_snapshots(id),
                        status_code INTEGER,
                        error_text TEXT,
                        captured_at TEXT NOT NULL,
                        UNIQUE (checkpoint_id, watch_id)
                    )
                    """
                )
                conn.execute(
                    """
                    INSERT INTO data_checkpoint_entries (
                        id,
                        checkpoint_id,
                        watch_id,
                        snapshot_id,
                        status_code,
                        error_text,
                        captured_at
                    )
                    SELECT
                        id,
                        checkpoint_id,
                        watch_id,
                        snapshot_id,
                        status_code,
                        error_text,
                        captured_at
                    FROM data_checkpoint_entries_legacy_fk
                    """
                )
                conn.execute("DROP TABLE data_checkpoint_entries_legacy_fk")
                conn.execute(
                    """
                    CREATE INDEX idx_data_checkpoint_entries_checkpoint_id
                        ON data_checkpoint_entries (checkpoint_id, watch_id)
                    """
                )
        finally:
            conn.execute("PRAGMA foreign_keys = ON")
