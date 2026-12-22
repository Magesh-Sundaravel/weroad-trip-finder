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


def test_langfuse_settings_default_to_cloud_without_keys(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for name in ("LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY", "LANGFUSE_BASE_URL"):
        monkeypatch.delenv(name, raising=False)
    settings = get_settings()
    assert settings.langfuse_public_key is None
    assert settings.langfuse_secret_key is None
    assert settings.langfuse_base_url == "https://cloud.langfuse.com"


def test_langfuse_settings_read_from_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LANGFUSE_PUBLIC_KEY", "pk-lf-test")
    monkeypatch.setenv("LANGFUSE_SECRET_KEY", "sk-lf-test")
    monkeypatch.setenv("LANGFUSE_BASE_URL", "https://us.cloud.langfuse.com")
    settings = get_settings()
    assert settings.langfuse_public_key == "pk-lf-test"
    assert settings.langfuse_secret_key is not None
    assert settings.langfuse_secret_key.get_secret_value() == "sk-lf-test"
    assert settings.langfuse_base_url == "https://us.cloud.langfuse.com"


def test_langfuse_secret_is_never_printed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LANGFUSE_SECRET_KEY", "sk-lf-test")
    settings = get_settings()
    assert "sk-lf-test" not in repr(settings)
    assert "sk-lf-test" not in str(settings)


def test_api_url_defaults_to_local_backend() -> None:
    assert get_settings().api_url == "http://localhost:8000"


def test_api_url_env_override(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("API_URL", "http://backend:9000")
    assert get_settings().api_url == "http://backend:9000"


def test_every_setting_is_listed_in_env_example() -> None:
    env_example = (Path(__file__).resolve().parents[2] / ".env.example").read_text()
    listed = {
        line.lstrip("# ").split("=")[0]
        for line in env_example.splitlines()
        if "=" in line
    }
    missing = {name.upper() for name in Settings.model_fields} - listed
    assert not missing
