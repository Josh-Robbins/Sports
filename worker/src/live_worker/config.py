from __future__ import annotations

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Worker configuration. The same values are read from the environment."""

    model_config = SettingsConfigDict(env_prefix="LIVE_", env_file=".env", extra="ignore")

    database_url: str = "file:./data/live.db"
    season: int = 2026
    snapshot_dir: str = "./data/snapshots"
    worker_id: str = "worker-1"
    max_attempts: int = 5
    backoff_base_seconds: int = 30
    backoff_max_seconds: int = 900

    @property
    def postgres(self) -> bool:
        return self.database_url.startswith(("postgres://", "postgresql://"))
