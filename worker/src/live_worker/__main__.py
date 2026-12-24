from __future__ import annotations

import argparse
import signal
import sys
from contextlib import closing

import structlog

from .config import Settings
from .db import Database
from .runner import Runner

log = structlog.get_logger()


def main() -> int:
    parser = argparse.ArgumentParser(prog="live-worker")
    parser.add_argument(
        "command",
        choices=["run-once", "daemon", "model-once", "news-once", "bracket-once"],
        help=(
            "run-once claims one job; daemon listens on Postgres; "
            "model-once, news-once and bracket-once run directly"
        ),
    )
    parser.add_argument("--source", default="ncaa-bracket")
    args = parser.parse_args()

    settings = Settings()
    db = Database(settings)
    runner = Runner(settings, db)

    try:
        if args.command == "run-once":
            processed = runner.process_one()
            if not processed:
                print("no queued job")
            return 0

        if args.command == "model-once":
            runner.run_model(0, {"season": settings.season})
            return 0

        if args.command == "news-once":
            runner.run_news_once(settings.season)
            return 0

        if args.command == "bracket-once":
            runner.run_bracket_once(settings.season)
            return 0

        return daemon(runner)
    finally:
        runner.close()


class _Stop(BaseException):
    """Raised from the signal handler to break the blocking wait."""


def daemon(runner: Runner) -> int:
    if not runner.settings.postgres:
        print("daemon needs the Postgres profile; use run-once with SQLite", file=sys.stderr)
        return 2

    def handle(_signum: int, _frame: object) -> None:
        raise _Stop

    signal.signal(signal.SIGINT, handle)
    signal.signal(signal.SIGTERM, handle)

    runner.db.recover_jobs()
    log.info("worker listening", worker_id=runner.settings.worker_id)

    import psycopg

    connection = psycopg.connect(
        runner.settings.database_url, autocommit=True, application_name="live-worker-listener"
    )
    # Listen before the first claim: a notification that arrives while we work
    # is queued by psycopg, so there is no lost-wakeup window.
    try:
        connection.execute("LISTEN live_jobs")
        while True:
            if runner.process_one():
                continue
            # A deadline wakes a delayed retry even when no new job arrives.
            delay = runner.db.next_job_delay()
            with closing(connection.notifies(timeout=delay, stop_after=1)) as notifications:
                next(notifications, None)
    except _Stop:
        log.info("worker stopping")
    finally:
        connection.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
