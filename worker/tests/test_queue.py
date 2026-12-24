from unittest.mock import Mock

import pytest

from live_worker import __main__ as main_module
from live_worker.config import Settings
from live_worker.db import Database
from live_worker.runner import Runner


def test_job_lock_released_on_interrupted_work() -> None:
    db = Mock()
    db.claim_job.return_value = {"id": 1}
    runner = Runner(Settings(database_url="file:unused"), db)
    runner.run_job = Mock(side_effect=KeyboardInterrupt)
    try:
        with pytest.raises(KeyboardInterrupt):
            runner.process_one()
        db.release_job.assert_called_once()
    finally:
        runner.close()


@pytest.mark.parametrize("delay, expected", [(None, None), (-1, 0.05), (30, 30)])
def test_wait_uses_retry_deadline(delay: float | None, expected: float | None) -> None:
    db = Database(Settings(database_url="postgresql://unused"))
    db.query = Mock(return_value=[{"delay": delay}])
    assert db.next_job_delay() == expected


def test_daemon_wakes_after_retry_deadline(monkeypatch: pytest.MonkeyPatch) -> None:
    runner = Mock()
    runner.settings = Settings(database_url="postgresql://unused")
    runner.process_one.side_effect = [False, main_module._Stop()]
    runner.db.next_job_delay.return_value = 0.1
    connection = Mock()
    closed = []

    def notifications(**kwargs: object):
        assert kwargs == {"timeout": 0.1, "stop_after": 1}
        try:
            yield from ()
        finally:
            closed.append(True)

    connection.notifies.side_effect = notifications
    monkeypatch.setattr("psycopg.connect", Mock(return_value=connection))
    monkeypatch.setattr(main_module.signal, "signal", Mock())
    assert main_module.daemon(runner) == 0
    assert runner.process_one.call_count == 2
    assert closed == [True]
    connection.close.assert_called_once()


def test_postgres_snapshot_uses_boolean() -> None:
    db = Database(Settings(database_url="postgresql://unused"))
    db.execute = Mock()
    db.query = Mock(return_value=[{"id": 1}])
    db.record_snapshot(
        source="test",
        url="url",
        checksum="hash",
        storage_path="path",
        fetched_at="now",
        size=1,
        etag="",
        changed=True,
    )
    assert db.execute.call_args.args[1][-1] is True
