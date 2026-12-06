from datetime import date
from pathlib import Path

import pytest

from config import Settings, get_settings


@pytest.fixture(autouse=True)
def isolated_settings(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("DEMO_TODAY", raising=False)
    monkeypatch.setitem(Settings.model_config, "env_file", None)
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def test_demo_today_defaults_to_export_date() -> None:
    assert get_settings().demo_today == date(2026, 10, 16)


def test_demo_today_env_override(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DEMO_TODAY", "2027-01-05")
    assert get_settings().demo_today == date(2027, 1, 5)


def test_data_dir_points_at_repo_data_folder() -> None:
    data_dir = get_settings().data_dir
    assert data_dir.is_dir()
    assert (data_dir / "trips.json").is_file()
    assert data_dir == Path(__file__).resolve().parents[2] / "data"
