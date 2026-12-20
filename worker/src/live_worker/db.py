from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from typing import Any

from .config import Settings

try:  # psycopg is only needed for the Postgres profile.
    import psycopg
except ImportError:  # pragma: no cover - the SQLite profile has no psycopg
    psycopg = None


def utc_now() -> datetime:
    return datetime.now(UTC)


def timestamp(value: datetime | None = None) -> str:
    return (value or utc_now()).isoformat(sep=" ", timespec="microseconds")


def _row_dict(cursor: Any, row: Any) -> dict[str, Any]:
    columns = [column[0] for column in cursor.description]
    return dict(zip(columns, row, strict=False))


class Database:
    """Small SQL layer. The worker never owns the schema; Ent does."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def _sql(self, sql: str) -> str:
        if self.settings.postgres:
            return sql.replace("?", "%s")
        return sql

    @contextmanager
    def connect(self) -> Iterator[Any]:
        if self.settings.postgres:
            if psycopg is None:
                raise RuntimeError("psycopg is required for the Postgres profile")
            conn = psycopg.connect(
                self.settings.database_url,
                application_name="live-worker",
            )
            try:
                yield conn
                conn.commit()
            except Exception:
                conn.rollback()
                raise
            finally:
                conn.close()
            return

        path = self.settings.database_url.removeprefix("file:").split("?", 1)[0]
        conn = sqlite3.connect(path, timeout=5)
        conn.row_factory = sqlite3.Row
        try:
            conn.execute("PRAGMA busy_timeout = 5000")
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def query(self, sql: str, params: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
        with self.connect() as conn:
            cursor = conn.cursor()
            cursor.execute(self._sql(sql), params)
            if cursor.description is None:
                return []
            return [_row_dict(cursor, row) for row in cursor.fetchall()]

    def execute(self, sql: str, params: tuple[Any, ...] = ()) -> int:
        with self.connect() as conn:
            cursor = conn.cursor()
            cursor.execute(self._sql(sql), params)
            return cursor.rowcount if cursor.rowcount is not None else 0

    # --- reads -----------------------------------------------------------

    def load_games(self, season: int) -> list[dict[str, Any]]:
        return self.query(
            """
            SELECT bracket_id, next_bracket_id, slot_in_next, round_number, round_label,
                   region, status, starts_at, team_a_team_id, team_a_name, team_a_seed,
                   team_a_score, team_b_team_id, team_b_name, team_b_seed, team_b_score,
                   official_winner_team_id
            FROM games
            WHERE season = ?
            ORDER BY round_number, bracket_id
            """,
            (season,),
        )

    def load_stats(self, season: int) -> dict[str, dict[str, Any]]:
        rows = self.query(
            "SELECT team_name, values_json FROM team_stats WHERE season = ?",
            (season,),
        )
        stats: dict[str, dict[str, Any]] = {}
        for row in rows:
            try:
                stats[row["team_name"]] = json.loads(row["values_json"])
            except (TypeError, ValueError):
                continue
        return stats

    def load_team_names(self, season: int) -> list[str]:
        del season  # Team names are global; the parameter keeps the call site clear.
        rows = self.query("SELECT name FROM teams ORDER BY name")
        return [str(row["name"]) for row in rows if row["name"]]

    def season_exists(self, season: int) -> bool:
        rows = self.query("SELECT 1 FROM tournaments WHERE season = ? LIMIT 1", (season,))
        return bool(rows)

    # --- writes ----------------------------------------------------------

    def write_output(self, job_id: int, kind: str, season: int, payload: dict[str, Any]) -> int:
        created = timestamp()
        with self.connect() as conn:
            cursor = conn.cursor()
            cursor.execute(
                self._sql(
                    """
                    INSERT INTO model_outputs
                        (job_id, kind, schema_version, season, payload_json, created_at)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """
                ),
                (
                    job_id,
                    kind,
                    int(payload.get("schema_version", 1)),
                    season,
                    json.dumps(payload, separators=(",", ":")),
                    created if not self.settings.postgres else utc_now(),
                ),
            )
            output_id = cursor.lastrowid if not self.settings.postgres else None
            if self.settings.postgres:
                cursor.execute("SELECT lastval() AS id")
                output_id = cursor.fetchone()[0]
            if self.settings.postgres:
                cursor.execute("SELECT pg_notify('live_outputs', %s)", (str(output_id),))
            return int(output_id or 0)

    def record_ingest_run(
        self,
        *,
        job_id: int,
        source: str,
        started_at: str,
        outcome: str,
        status_code: int = 0,
        error: str = "",
        snapshot_id: int = 0,
        detail: str = "",
    ) -> None:
        self.execute(
            """
            INSERT INTO ingest_runs
                (job_id, source, started_at, finished_at, outcome, status_code, error,
                 snapshot_id, detail)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                job_id,
                source,
                started_at,
                timestamp() if not self.settings.postgres else utc_now().isoformat(),
                outcome,
                status_code,
                error,
                snapshot_id,
                detail,
            ),
        )

    def record_snapshot(
        self,
        *,
        source: str,
        url: str,
        checksum: str,
        storage_path: str,
        fetched_at: str,
        size: int,
        etag: str,
        changed: bool,
    ) -> int:
        self.execute(
            """
            INSERT INTO source_snapshots
                (source, url, checksum, storage_path, fetched_at, bytes, etag, changed)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                source,
                url,
                checksum,
                storage_path,
                fetched_at,
                size,
                etag,
                1 if changed else 0,
            ),
        )
        rows = self.query("SELECT MAX(id) AS id FROM source_snapshots")
        return int(rows[0]["id"] or 0) if rows else 0

    # --- queue -----------------------------------------------------------

    def claim_job(self) -> dict[str, Any] | None:
        if self.settings.postgres:
            return self._claim_postgres()
        return self._claim_sqlite()

    def _claim_sqlite(self) -> dict[str, Any] | None:
        now = utc_now().isoformat(sep=" ", timespec="microseconds")
        with self.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            cursor = conn.cursor()
            cursor.execute(
                """
                SELECT id, kind, payload_json, attempts
                FROM jobs
                WHERE status = 'queued' AND run_after <= ?
                ORDER BY id
                LIMIT 1
                """,
                (now,),
            )
            row = cursor.fetchone()
            if row is None:
                conn.rollback()
                return None
            job_id = int(row["id"])
            cursor.execute(
                """
                UPDATE jobs
                SET status = 'running', started_at = ?, attempts = attempts + 1
                WHERE id = ?
                """,
                (now, job_id),
            )
            return {
                "id": job_id,
                "kind": row["kind"],
                "payload": json.loads(row["payload_json"] or "{}"),
                "attempts": int(row["attempts"]) + 1,
            }

    def _claim_postgres(self) -> dict[str, Any] | None:
        if psycopg is None:
            raise RuntimeError("psycopg is required for the Postgres profile")
        with self.connect() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                UPDATE jobs SET status = 'running', started_at = now(),
                       attempts = attempts + 1
                WHERE id = (
                    SELECT id FROM jobs
                    WHERE status = 'queued' AND run_after <= now()
                    ORDER BY id
                    FOR UPDATE SKIP LOCKED
                    LIMIT 1
                )
                RETURNING id, kind, payload_json, attempts
                """
            )
            row = cursor.fetchone()
            if row is None:
                return None
            return {
                "id": int(row[0]),
                "kind": row[1],
                "payload": json.loads(row[2] or "{}"),
                "attempts": int(row[3]),
            }

    def finish_job(self, job_id: int, *, outcome: str, error: str = "") -> None:
        self.execute(
            "UPDATE jobs SET status = ?, finished_at = ?, error = ? WHERE id = ?",
            (
                outcome,
                timestamp() if not self.settings.postgres else utc_now().isoformat(),
                error[:1000],
                job_id,
            ),
        )

    def retry_job(self, job_id: int, *, attempts: int, error: str) -> None:
        delay = min(
            self.settings.backoff_base_seconds * (2 ** max(0, attempts - 1)),
            self.settings.backoff_max_seconds,
        )
        if self.settings.postgres:
            self.execute(
                """
                UPDATE jobs SET status = 'queued', error = ?,
                       run_after = now() + make_interval(secs => ?)
                WHERE id = ?
                """,
                (error[:1000], delay, job_id),
            )
            return
        from datetime import timedelta

        retry_at = utc_now() + timedelta(seconds=delay)
        run_after = retry_at.isoformat(sep=" ", timespec="microseconds")
        self.execute(
            "UPDATE jobs SET status = 'queued', error = ?, run_after = ? WHERE id = ?",
            (error[:1000], run_after, job_id),
        )

    def mark_source_checked(self, source: str, outcome: str) -> None:
        self.execute(
            "UPDATE source_states SET last_checked_at = ?, last_outcome = ? WHERE source = ?",
            (
                timestamp() if not self.settings.postgres else utc_now().isoformat(),
                outcome,
                source,
            ),
        )
