"""The Cloud Run service definition keeps the deploy guarantees (ADR-0013)."""

import re
from pathlib import Path

import pytest
import yaml

SERVICE = Path(__file__).resolve().parents[2] / "deploy" / "service.yaml"
SECRET_ENV = {"ANTHROPIC_API_KEY", "DATABASE_URL", "LANGFUSE_SECRET_KEY"}


@pytest.fixture(scope="module")
def service() -> dict:
    return yaml.safe_load(SERVICE.read_text())


def containers(service: dict) -> dict[str, dict]:
    return {c["name"]: c for c in service["spec"]["template"]["spec"]["containers"]}


def test_runs_exactly_one_instance(service: dict) -> None:
    ann = service["spec"]["template"]["metadata"]["annotations"]
    assert ann["autoscaling.knative.dev/minScale"] == "1"
    assert ann["autoscaling.knative.dev/maxScale"] == "1"


def test_only_the_frontend_has_a_port(service: dict) -> None:
    c = containers(service)
    assert set(c) == {"frontend", "backend"}
    assert c["frontend"]["ports"]
    assert "ports" not in c["backend"]


def test_frontend_reaches_backend_on_localhost(service: dict) -> None:
    env = {e["name"]: e.get("value") for e in containers(service)["frontend"]["env"]}
    assert env["API_URL"] == "http://localhost:8000"


def test_secrets_come_from_secret_manager(service: dict) -> None:
    env = {e["name"]: e for e in containers(service)["backend"]["env"]}
    for name in SECRET_ENV:
        assert "value" not in env[name]
        assert "secretKeyRef" in env[name]["valueFrom"]


def test_no_literal_key_in_the_file() -> None:
    assert not re.search(r"sk-ant|sk-lf-|AIza", SERVICE.read_text())


def test_other_vars_are_plain_and_include_demo_today(service: dict) -> None:
    env = {e["name"]: e for e in containers(service)["backend"]["env"]}
    plain = {n for n, e in env.items() if "value" in e}
    assert {"DEMO_TODAY", "LLM_MODEL", "LLM_EFFORT", "PROMPT_VERSION"} <= plain
    assert {"TRACE_SOURCE", "LANGFUSE_PUBLIC_KEY", "LANGFUSE_BASE_URL"} <= plain


def test_backend_has_a_health_startup_probe(service: dict) -> None:
    probe = containers(service)["backend"]["startupProbe"]
    assert probe["httpGet"]["path"] == "/health"
