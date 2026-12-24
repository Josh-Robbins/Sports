"""Deterministic test data for an isolated database; never fetches live feeds."""

from live_worker.config import Settings
from live_worker.db import Database, timestamp
from live_worker.runner import Runner

settings = Settings()
db = Database(settings)
runner = Runner(settings, db)
try:
    runner.run_model(0, {"season": settings.season})
finally:
    runner.close()
db.write_output(
    0,
    "news",
    settings.season,
    {
        "schema_version": 1,
        "kind": "news",
        "season": settings.season,
        "generated_at": timestamp(),
        "items": [
            {
                "id": f"fixture-{index}",
                "headline": f"Duke tournament news {index + 1}",
                "summary": "Tournament coverage for browser tests.",
                "url": f"https://example.com/news/{index}",
                "source": "espn",
                "published_at": "2026-03-01T12:00:00Z",
                "teams": ["Duke"],
                "sentiment": -0.5 if index % 2 else 0.5,
                "sentiment_label": "negative" if index % 2 else "positive",
            }
            for index in range(12)
        ],
    },
)
