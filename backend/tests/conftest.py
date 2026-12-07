from collections.abc import Iterator

import pytest

from config import get_settings


@pytest.fixture(autouse=True)
def trace_source(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Mark every test's turns as tests, so nothing is ever sent to Langfuse."""
    monkeypatch.setenv("TRACE_SOURCE", "test")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()
