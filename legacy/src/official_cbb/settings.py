from __future__ import annotations

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class AppSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="OFFICIAL_CBB_",
        env_file=".env",
        env_file_encoding="utf-8",
    )

    app_name: str = "NCAA + ESPN CBB Data Store"
    app_env: str = "development"
    db_path: str = "data/official_cbb.sqlite3"
    snapshots_dir: str = "data/snapshots"
    http_timeout_seconds: float = 30.0
    http_follow_redirects: bool = True
    user_agent: str = Field(default="official-cbb-data/0.1")
    watch_scheduler_enabled: bool = True
    watch_scheduler_interval_seconds: int = 300
    watch_scheduler_batch_size: int = 10


def get_settings() -> AppSettings:
    return AppSettings()
