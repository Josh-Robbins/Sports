from __future__ import annotations

import json
import time
from typing import Any

import httpx
import structlog

from .config import Settings
from .contract import ModelPayload, NewsPayload, StatsPayload
from .db import Database, timestamp
from .model import MODEL_VERSION, build_predictions
from .sources import (
    ESPN_NEWS_URL,
    NCAA_STATS_URL,
    NEWS_HEADERS,
    SourceError,
    fetch,
    fetch_bracket,
    parse_bracket,
    parse_news,
    parse_stats,
    payload_to_dict,
    save_snapshot,
)

log = structlog.get_logger()

# The automatic and operator-triggered sources. "all" runs each of these.
INGEST_SOURCES = ("ncaa-bracket", "ncaa-stats", "espn-news")


class Runner:
    def __init__(self, settings: Settings, db: Database | None = None) -> None:
        self.settings = settings
        self.db = db or Database(settings)
        self.client = httpx.Client(timeout=httpx.Timeout(30.0, connect=10.0))

    def close(self) -> None:
        self.client.close()

    # --- jobs ------------------------------------------------------------

    def process_one(self) -> bool:
        job = self.db.claim_job()
        if job is None:
            return False
        self.run_job(job)
        return True

    def run_job(self, job: dict[str, Any]) -> None:
        job_id = int(job["id"])
        kind = str(job["kind"])
        payload = job.get("payload") or {}
        attempts = int(job.get("attempts") or 1)

        log.info("job start", job_id=job_id, kind=kind, attempts=attempts)
        try:
            if kind == "model":
                self.run_model(job_id, payload)
            elif kind == "ingest":
                self.run_ingest(job_id, payload)
            else:
                raise SourceError(f"unknown job kind {kind}")
        except Exception as error:  # noqa: BLE001 - the job record carries the error
            log.error("job failed", job_id=job_id, error=str(error))
            if attempts >= self.settings.max_attempts:
                self.db.finish_job(job_id, outcome="failed", error=str(error))
            else:
                self.db.retry_job(job_id, attempts=attempts, error=str(error))
            return

        self.db.finish_job(job_id, outcome="done")
        log.info("job done", job_id=job_id, kind=kind)

    # --- model -----------------------------------------------------------

    def run_model(self, job_id: int, payload: dict[str, Any]) -> None:
        season = int(payload.get("season") or self.settings.season)
        # The model keeps no cache, so every run projects every game.
        rows = self.db.load_games(season)
        if not rows:
            raise SourceError(f"no games for season {season}; run an ingest first")

        stats = self.db.load_stats(season)
        predictions, skipped = build_predictions(rows, stats)
        if not predictions:
            raise SourceError(f"model produced no predictions for season {season}")

        output = ModelPayload(
            season=season,
            model_version=MODEL_VERSION,
            generated_at=timestamp(),
            games=predictions,
        )
        self.db.write_output(job_id, "model", season, output.model_dump(mode="json"))
        log.info(
            "model output",
            season=season,
            predictions=len(predictions),
            skipped=skipped,
        )

    # --- ingest ----------------------------------------------------------

    def run_ingest(self, job_id: int, payload: dict[str, Any]) -> None:
        source = str(payload.get("source") or "ncaa-bracket")
        season = int(payload.get("season") or self.settings.season)
        full = bool(payload.get("full") or False)

        if source == "all":
            # Run every source. One failure does not stop the others; the job
            # fails at the end so a retry covers the failed source.
            first_error: Exception | None = None
            for name in INGEST_SOURCES:
                try:
                    self._run_source(name, season, job_id, full)
                except Exception as error:  # noqa: BLE001 - keep through the list
                    if first_error is None:
                        first_error = error
            if first_error is not None:
                raise first_error
            return

        self._run_source(source, season, job_id, full)

    def _run_source(self, source: str, season: int, job_id: int, full: bool) -> None:
        started = timestamp()
        try:
            if source == "ncaa-stats":
                output = self._ingest_stats(season, job_id, started, full=full)
            elif source == "ncaa-bracket":
                output = self._ingest_bracket(season, job_id, started, full=full)
            elif source == "espn-news":
                output = self._ingest_news(season, job_id, started, full=full)
            else:
                raise SourceError(f"unknown source {source}")
        except Exception as error:
            self.db.record_ingest_run(
                job_id=job_id,
                source=source,
                started_at=started,
                outcome="error",
                error=str(error)[:1000],
            )
            self.db.mark_source_checked(source, "error")
            raise

        if output is None:
            self.db.record_ingest_run(
                job_id=job_id,
                source=source,
                started_at=started,
                outcome="unchanged",
                detail="checksum matched the previous snapshot",
            )
            self.db.mark_source_checked(source, "unchanged")
            return

        self.db.record_ingest_run(
            job_id=job_id,
            source=source,
            started_at=started,
            outcome="updated",
            detail=output["detail"],
        )
        self.db.mark_source_checked(source, "updated")

    def _ingest_stats(
        self, season: int, job_id: int, started: str, *, full: bool = False
    ) -> dict[str, Any] | None:
        url = NCAA_STATS_URL.format(season=season)
        # A full run sends no ETag and skips the checksum shortcut, so the feed
        # is parsed and written again even when the source has not changed.
        etag = "" if full else self._last_etag("ncaa-stats")
        fetched = fetch(self.client, url, etag=etag)

        if not full:
            if fetched.status_code == 304:
                return None
            checksum = fetched.checksum
            if checksum == self._last_checksum("ncaa-stats"):
                self._record_snapshot("ncaa-stats", fetched, changed=False)
                return None

        try:
            raw = json.loads(fetched.body)
        except ValueError as error:
            raise SourceError("stats feed did not return JSON") from error

        stats = parse_stats(season, raw)
        self._record_snapshot("ncaa-stats", fetched, changed=True)

        output = StatsPayload(
            season=season,
            model_version="source-stats",
            generated_at=started,
            team_stats=stats,
        )
        self.db.write_output(job_id, "stats", season, output.model_dump(mode="json"))
        return {"detail": f"{len(stats)} team stat rows"}

    def _ingest_bracket(
        self, season: int, job_id: int, started: str, *, full: bool = False
    ) -> dict[str, Any] | None:
        fetched = fetch_bracket(
            self.client,
            season,
            season - 1,
            etag="" if full else self._last_etag("ncaa-bracket"),
        )
        if not full:
            if fetched.status_code == 304:
                return None
            if fetched.checksum == self._last_checksum("ncaa-bracket"):
                self._record_snapshot("ncaa-bracket", fetched, changed=False)
                return None

        payload = json.loads(fetched.body)
        bracket = parse_bracket(season, season - 1, payload)
        self._record_snapshot("ncaa-bracket", fetched, changed=True)

        body = payload_to_dict(bracket)
        output = {"schema_version": 1, "kind": "bracket", **body}
        self.db.write_output(job_id, "bracket", season, output)
        return {"detail": f"{len(bracket.games)} games"}

    def _ingest_news(
        self, season: int, job_id: int, started: str, *, full: bool = False
    ) -> dict[str, Any] | None:
        etag = "" if full else self._last_etag("espn-news")
        fetched = fetch(
            self.client,
            ESPN_NEWS_URL,
            params={"limit": "40"},
            etag=etag,
            headers=NEWS_HEADERS,
        )
        if not full:
            if fetched.status_code == 304:
                return None
            checksum = fetched.checksum
            if checksum == self._last_checksum("espn-news"):
                return None

        try:
            raw = json.loads(fetched.body)
        except ValueError as error:
            raise SourceError("news feed did not return JSON") from error

        items = parse_news(raw, self.db.load_team_names(season))
        self._record_snapshot("espn-news", fetched, changed=True)
        output = NewsPayload(
            season=season,
            generated_at=started,
            items=items,
        )
        self.db.write_output(job_id, "news", season, output.model_dump(mode="json"))
        return {"detail": f"{len(items)} headlines"}

    def run_news_once(self, season: int) -> None:
        result = self._ingest_news(season, 0, timestamp())
        if result is None:
            print("news unchanged")
            return
        print(f"news updated: {result['detail']}")

    def run_bracket_once(self, season: int) -> None:
        result = self._ingest_bracket(season, 0, timestamp())
        if result is None:
            print("bracket unchanged")
            return
        print(f"bracket updated: {result['detail']}")

    def _last_checksum(self, source: str) -> str:
        rows = self.db.query(
            "SELECT checksum FROM source_snapshots WHERE source = ? ORDER BY id DESC LIMIT 1",
            (source,),
        )
        return str(rows[0]["checksum"]) if rows else ""

    def _last_etag(self, source: str) -> str:
        rows = self.db.query(
            "SELECT etag FROM source_snapshots WHERE source = ? ORDER BY id DESC LIMIT 1",
            (source,),
        )
        return str(rows[0]["etag"]) if rows and rows[0]["etag"] else ""

    def _record_snapshot(self, source: str, fetched: Any, *, changed: bool) -> None:
        path = save_snapshot(self.settings.snapshot_dir, source, fetched)
        self.db.record_snapshot(
            source=source,
            url=fetched.url,
            checksum=fetched.checksum,
            storage_path=path,
            fetched_at=timestamp(),
            size=len(fetched.body),
            etag=fetched.etag,
            changed=changed,
        )

    # --- Postgres recovery ----------------------------------------------

    def recover(self) -> int:
        """Requeue jobs whose worker died. The advisory lock is the liveness check."""
        if not self.settings.postgres:
            return 0
        rows = self.db.query("SELECT id FROM jobs WHERE status = 'running'")
        recovered = 0
        for row in rows:
            job_id = int(row["id"])
            locked = self.db.query("SELECT pg_try_advisory_lock(?) AS ok", (job_id,))
            if not locked or not locked[0]["ok"]:
                continue
            self.db.execute(
                "UPDATE jobs SET status = 'queued', started_at = NULL WHERE id = ?",
                (job_id,),
            )
            self.db.execute("SELECT pg_advisory_unlock(?)", (job_id,))
            recovered += 1
            log.warn("requeued orphaned job", job_id=job_id)
        return recovered


def sleep(seconds: float) -> None:
    time.sleep(seconds)
