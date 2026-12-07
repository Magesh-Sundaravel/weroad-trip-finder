from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    """Application settings, read from env vars and the repo-root `.env`.

    Attributes:
        demo_today: The date treated as "today" everywhere (ADR-0001).
        data_dir: Folder holding the read-only source data.
        llm_model: Model id the assistant calls (ADR-0006).
        llm_effort: Effort sent to the model (ADR-0006).
        prompt_version: Selects `agent/prompts/system_<version>.md`.
        anthropic_api_key: API key; only needed for real `/chat` calls.
        trace_dir: Folder for the daily trace files, one JSON line per turn.
        trace_source: What produced the traces: tests, the dev server or evals.
        langfuse_public_key: Langfuse project public key.
        langfuse_secret_key: Langfuse project secret key; never printed.
        langfuse_base_url: Langfuse server (EU cloud by default).
    """

    model_config = SettingsConfigDict(env_file=REPO_ROOT / ".env", extra="ignore")

    demo_today: date = date(2026, 10, 16)
    data_dir: Path = REPO_ROOT / "data"
    llm_model: str = "claude-haiku-5-5"
    llm_effort: Literal["low", "medium", "high", "xhigh", "max"] = "low"
    prompt_version: str = "v1"
    anthropic_api_key: SecretStr | None = None
    trace_dir: Path = REPO_ROOT / "traces"
    trace_source: Literal["test", "dev", "eval"] = "dev"
    langfuse_public_key: str | None = None
    langfuse_secret_key: SecretStr | None = None
    langfuse_base_url: str = "https://cloud.langfuse.com"


@lru_cache
def get_settings() -> Settings:
    """Return the cached application settings."""
    return Settings()
