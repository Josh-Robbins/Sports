from __future__ import annotations

import threading

from apscheduler.schedulers.blocking import BlockingScheduler

from .http_client import OfficialHTTPClient
from .settings import get_settings
from .store import OfficialCBBStore
from .watching import SourceWatchService


def main() -> None:
    settings = get_settings()
    store = OfficialCBBStore(
        db_path=settings.db_path,
        snapshots_dir=settings.snapshots_dir,
    )
    store.initialize()
    store.seed_default_sources()
    http_client = OfficialHTTPClient(settings)
    refresh_lock = threading.Lock()

    def run_due_watches() -> None:
        if not refresh_lock.acquire(blocking=False):
            return
        try:
            SourceWatchService(store, http_client).run_due_watches(
                limit=settings.watch_scheduler_batch_size
            )
        finally:
            refresh_lock.release()

    scheduler = BlockingScheduler(timezone="UTC")
    scheduler.add_job(
        run_due_watches,
        "interval",
        seconds=settings.watch_scheduler_interval_seconds,
        id="source-watch-poller",
        replace_existing=True,
        max_instances=1,
        coalesce=True,
    )

    try:
        run_due_watches()
        scheduler.start()
    finally:
        scheduler.shutdown(wait=False)
        http_client.close()


if __name__ == "__main__":
    main()
