from collections.abc import Iterator

import pytest

from config import get_settings


@pytest.fixture(autouse=True)
def trace_source(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Never send tests to Langfuse, and never read a developer's database."""
    monkeypatch.setenv("TRACE_SOURCE", "test")
    monkeypatch.setenv("DATABASE_URL", "")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()
