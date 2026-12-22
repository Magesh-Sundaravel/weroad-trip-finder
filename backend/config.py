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
        database_url: Postgres with the ingested catalog (ADR-0025). Unset means
            the JSON files and the in-memory keyword search.
        test_database_url: Throwaway Postgres for `tests/test_store.py`, which wipes
            it; those tests are skipped when unset.
        embedding_cache_dir: Where the embedding model is cached; unset uses
            fastembed's default.
        llm_model: Model id the assistant calls (ADR-0006).
        llm_effort: Effort sent to the model (ADR-0006).
        prompt_version: Selects `agent/prompts/system_<version>.md`.
        anthropic_api_key: API key; only needed for real `/chat` calls.
        trace_source: What produced the traces: tests, the dev server or evals.
        langfuse_public_key: Langfuse project public key.
        langfuse_secret_key: Langfuse project secret key; never printed.
        langfuse_base_url: Langfuse server (EU cloud by default).
        api_url: Backend address the frontend calls.
        assistant_enabled: Kill switch; False makes `/chat` answer 503.
        max_turns_per_session: Turns one session may take before `/chat` answers 429.
        daily_turn_limit: Turns all sessions may take per UTC day.
        daily_cost_limit_usd: LLM spend all sessions may reach per UTC day.
        update_snapshots: Tests rewrite the tool schema snapshots instead of
            comparing with them.
    """

    model_config = SettingsConfigDict(env_file=REPO_ROOT / ".env", extra="ignore")

    demo_today: date = date(2026, 10, 16)
    data_dir: Path = REPO_ROOT / "data"
    database_url: SecretStr | None = None
    test_database_url: SecretStr | None = None
    embedding_cache_dir: str | None = None
    llm_model: str = "claude-haiku-5-5"
    llm_effort: Literal["low", "medium", "high", "xhigh", "max"] = "low"
    prompt_version: str = "v14"
    anthropic_api_key: SecretStr | None = None
    trace_source: Literal["test", "dev", "eval"] = "dev"
    langfuse_public_key: str | None = None
    langfuse_secret_key: SecretStr | None = None
    langfuse_base_url: str = "https://cloud.langfuse.com"
    api_url: str = "http://localhost:8000"
    assistant_enabled: bool = True
    max_turns_per_session: int = 20
    daily_turn_limit: int = 300
    daily_cost_limit_usd: float = 0.50
    update_snapshots: bool = False


@lru_cache
def get_settings() -> Settings:
    """Return the cached application settings."""
    return Settings()
