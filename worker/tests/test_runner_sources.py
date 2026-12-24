from typing import Any

import pytest

import live_worker.runner as runner_module
from live_worker.config import Settings
from live_worker.runner import INGEST_SOURCES, Runner
from live_worker.sources import Fetched, SourceError


class FakeDB:
    def __init__(self) -> None:
        self.runs: list[dict[str, Any]] = []
        self.checked: list[tuple[str, str]] = []
        self.outputs: list[tuple[str, dict[str, Any]]] = []
        self.snapshots: list[tuple[str, bool]] = []
        self.last_etag = '"etag-1"'
        self.last_checksum = ""

    def query(self, sql: str, params: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
        del params
        if "source_snapshots" in sql:
            return [{"etag": self.last_etag, "checksum": self.last_checksum}]
        return []

    def write_output(self, job_id: int, kind: str, season: int, payload: dict[str, Any]) -> int:
        del job_id, season
        self.outputs.append((kind, payload))
        return 1

    def record_snapshot(self, **kwargs: Any) -> int:
        self.snapshots.append((kwargs["source"], kwargs["changed"]))
        return 1

    def record_ingest_run(self, **kwargs: Any) -> None:
        self.runs.append(kwargs)

    def mark_source_checked(self, source: str, outcome: str) -> None:
        self.checked.append((source, outcome))


def make_runner(tmp_path: Any, db: FakeDB) -> Runner:
    settings = Settings(
        database_url="file:unused.db",
        season=2026,
        snapshot_dir=str(tmp_path),
    )
    return Runner(settings, db)  # type: ignore[arg-type]


def test_full_ingest_ignores_etag_and_checksum(tmp_path: Any, monkeypatch: Any) -> None:
    db = FakeDB()
    body = b'{"tournamentTeams":[]}'
    db.last_checksum = Fetched(url="u", body=body, status_code=200, etag='"etag-1"').checksum
    runner = make_runner(tmp_path, db)
    calls: list[str] = []

    def fake_fetch(
        client: Any, url: str, *, params: Any = None, etag: str = "", headers: Any = None
    ) -> Fetched:
        del client, params, headers
        calls.append(etag)
        return Fetched(url=url, body=body, status_code=200, etag='"etag-2"')

    monkeypatch.setattr(runner_module, "fetch", fake_fetch)
    monkeypatch.setattr(runner_module, "parse_stats", lambda season, raw: [])
    try:
        runner.run_ingest(9, {"source": "ncaa-stats", "full": True})
    finally:
        runner.close()

    assert calls == [""]
    assert db.runs[-1]["outcome"] == "updated"
    assert db.outputs and db.outputs[0][0] == "stats"
    assert db.snapshots == [("ncaa-stats", True)]


def test_ingest_without_full_skips_unchanged_feed(tmp_path: Any, monkeypatch: Any) -> None:
    db = FakeDB()
    body = b"same body"
    db.last_checksum = Fetched(url="u", body=body, status_code=200, etag='"etag-1"').checksum
    runner = make_runner(tmp_path, db)
    calls: list[str] = []

    def fake_fetch(
        client: Any, url: str, *, params: Any = None, etag: str = "", headers: Any = None
    ) -> Fetched:
        del client, params, headers
        calls.append(etag)
        return Fetched(url=url, body=body, status_code=200, etag='"etag-1"')

    monkeypatch.setattr(runner_module, "fetch", fake_fetch)
    try:
        runner.run_ingest(9, {"source": "ncaa-stats"})
    finally:
        runner.close()

    assert calls == ['"etag-1"']
    assert db.runs[-1]["outcome"] == "unchanged"
    assert not db.outputs
    assert db.snapshots == [("ncaa-stats", False)]


def test_failed_output_does_not_cache_success(tmp_path: Any, monkeypatch: Any) -> None:
    db = FakeDB()
    runner = make_runner(tmp_path, db)
    fetched = Fetched(url="u", body=b"{}", status_code=200, etag="new")
    monkeypatch.setattr(runner_module, "fetch", lambda *args, **kwargs: fetched)
    monkeypatch.setattr(runner_module, "parse_stats", lambda season, raw: [])

    def fail_write(*args: Any, **kwargs: Any) -> None:
        raise RuntimeError("database unavailable")

    monkeypatch.setattr(db, "write_output", fail_write)
    try:
        with pytest.raises(RuntimeError, match="database unavailable"):
            runner.run_ingest(1, {"source": "ncaa-stats"})
    finally:
        runner.close()
    assert db.snapshots == []
    assert db.runs[-1]["outcome"] == "error"


def test_all_source_runs_every_source(tmp_path: Any, monkeypatch: Any) -> None:
    db = FakeDB()
    runner = make_runner(tmp_path, db)
    calls: list[tuple[str, bool]] = []
    methods = {
        "ncaa-bracket": "_ingest_bracket",
        "ncaa-stats": "_ingest_stats",
        "espn-news": "_ingest_news",
    }

    for name, attr in methods.items():

        def fake(
            season: int, job_id: int, started: str, *, full: bool = False, _name: str = name
        ) -> dict[str, Any]:
            del season, job_id, started
            calls.append((_name, full))
            return {"detail": "ok"}

        monkeypatch.setattr(runner, attr, fake)

    runner.run_ingest(9, {"source": "all", "full": True})

    assert calls == [(name, True) for name in INGEST_SOURCES]
    assert [run["source"] for run in db.runs] == list(INGEST_SOURCES)
    assert all(run["outcome"] == "updated" for run in db.runs)


def test_all_source_continues_after_a_failure(tmp_path: Any, monkeypatch: Any) -> None:
    db = FakeDB()
    runner = make_runner(tmp_path, db)

    def ok(season: int, job_id: int, started: str, *, full: bool = False) -> dict[str, Any]:
        del season, job_id, started, full
        return {"detail": "ok"}

    def boom(season: int, job_id: int, started: str, *, full: bool = False) -> dict[str, Any]:
        del season, job_id, started, full
        raise SourceError("stats down")

    monkeypatch.setattr(runner, "_ingest_bracket", ok)
    monkeypatch.setattr(runner, "_ingest_stats", boom)
    monkeypatch.setattr(runner, "_ingest_news", ok)

    with pytest.raises(SourceError, match="stats down"):
        runner.run_ingest(9, {"source": "all"})

    outcomes = {run["source"]: run["outcome"] for run in db.runs}
    assert outcomes == {
        "ncaa-bracket": "updated",
        "ncaa-stats": "error",
        "espn-news": "updated",
    }
