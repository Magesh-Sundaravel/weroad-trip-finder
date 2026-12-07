from collections.abc import Iterator
from pathlib import Path

import pytest

from config import get_settings


@pytest.fixture(autouse=True)
def trace_dir(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Iterator[Path]:
    """Send every test's trace files to a temporary folder, marked as tests."""
    path = tmp_path / "traces"
    monkeypatch.setenv("TRACE_DIR", str(path))
    monkeypatch.setenv("TRACE_SOURCE", "test")
    get_settings.cache_clear()
    yield path
    get_settings.cache_clear()
