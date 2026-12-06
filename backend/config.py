from datetime import date
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    """Application settings, read from env vars and the repo-root `.env`.

    Attributes:
        demo_today: The date treated as "today" everywhere (ADR-0001).
        data_dir: Folder holding the read-only source data.
    """

    model_config = SettingsConfigDict(env_file=REPO_ROOT / ".env", extra="ignore")

    demo_today: date = date(2026, 10, 16)
    data_dir: Path = REPO_ROOT / "data"


@lru_cache
def get_settings() -> Settings:
    """Return the cached application settings."""
    return Settings()
