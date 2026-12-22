from collections.abc import Iterator
from datetime import UTC, datetime
from typing import Any

import pytest
from anthropic.types import Usage
from fastapi.testclient import TestClient

from agent.trace import LLMCallTrace
from api.deps import get_guard, get_llm_client
from config import Settings
from guard import CostGuard
from main import app
from observability.prices import turn_cost_usd
from tests.fake_llm import ScriptedClient, reply, text


@pytest.fixture
def client() -> Iterator[TestClient]:
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


def _setup(**limits: Any) -> tuple[ScriptedClient, CostGuard]:
    """A fake LLM that answers every turn, and a guard with the given limits."""
    fake = ScriptedClient(*[reply(text("ok")) for _ in range(10)])
    guard = CostGuard(Settings(_env_file=None, **limits))
    app.dependency_overrides[get_llm_client] = lambda: fake
    app.dependency_overrides[get_guard] = lambda: guard
    return fake, guard


def _chat(client: TestClient, session_id: str | None = "s1"):
    return client.post(
        "/chat", json={"state": {}, "message": "hi", "session_id": session_id}
    )


def _assert_blocked(response, status: int, reason: str) -> None:
    assert response.status_code == status
    body = response.json()
    assert set(body) == {"message", "assistant_available", "reason"}
    assert body["assistant_available"] is False
    assert body["reason"] == reason
    assert body["message"]


def test_kill_switch_answers_503_without_calling_the_llm(client: TestClient) -> None:
    fake, _ = _setup(assistant_enabled=False)

    _assert_blocked(_chat(client), 503, "assistant_disabled")
    assert fake.requests == []


def test_session_limit_answers_429_without_calling_the_llm(client: TestClient) -> None:
    fake, _ = _setup(max_turns_per_session=2)

    assert _chat(client).status_code == 200
    assert _chat(client).status_code == 200
    calls = len(fake.requests)
    _assert_blocked(_chat(client), 429, "session_limit")
    assert len(fake.requests) == calls
    assert _chat(client, "another-session").status_code == 200


def test_daily_turn_limit_answers_429_without_calling_the_llm(
    client: TestClient,
) -> None:
    fake, _ = _setup(daily_turn_limit=2)

    assert _chat(client, "a").status_code == 200
    assert _chat(client, "b").status_code == 200
    calls = len(fake.requests)
    _assert_blocked(_chat(client, "c"), 429, "daily_turn_limit")
    assert len(fake.requests) == calls


def test_daily_cost_limit_answers_429_without_calling_the_llm(
    client: TestClient,
) -> None:
    # one scripted turn of 1M output tokens on Haiku costs $0.50
    fake = ScriptedClient(
        reply(text("ok"), usage=Usage(input_tokens=0, output_tokens=1_000_000))
    )
    guard = CostGuard(Settings(_env_file=None, daily_cost_limit_usd=0.50))
    app.dependency_overrides[get_llm_client] = lambda: fake
    app.dependency_overrides[get_guard] = lambda: guard

    assert _chat(client).status_code == 200
    _assert_blocked(_chat(client, "other"), 429, "daily_cost_limit")
    assert len(fake.requests) == 1


def test_kill_switch_wins_over_the_other_guards(client: TestClient) -> None:
    _setup(assistant_enabled=False, max_turns_per_session=0, daily_turn_limit=0)

    _assert_blocked(_chat(client), 503, "assistant_disabled")


def test_without_a_session_id_only_the_session_limit_is_skipped(
    client: TestClient,
) -> None:
    _setup(max_turns_per_session=1, daily_turn_limit=2)

    assert _chat(client, None).status_code == 200
    assert _chat(client, None).status_code == 200
    _assert_blocked(_chat(client, None), 429, "daily_turn_limit")


def test_daily_counters_reset_at_utc_midnight() -> None:
    clock = [datetime(2026, 12, 9, 23, 59, tzinfo=UTC)]
    guard = CostGuard(
        Settings(_env_file=None, daily_turn_limit=1, max_turns_per_session=1),
        now=lambda: clock[0],
    )
    guard.record("s1", 0.0)
    assert guard.check("s1") is not None

    clock[0] = datetime(2026, 12, 10, 0, 0, tzinfo=UTC)

    assert guard.check("s1") is None


def _call(model: str) -> LLMCallTrace:
    return LLMCallTrace(
        model=model,
        latency_ms=0,
        input_tokens=1_000_000,
        output_tokens=1_000_000,
        cache_read_tokens=0,
        cache_write_tokens=0,
        stop_reason="end_turn",
    )


def test_turn_cost_prices_usage_and_unknown_models_at_the_dearest() -> None:
    assert turn_cost_usd([_call("claude-haiku-5-5")]) == pytest.approx(0.60)
    assert turn_cost_usd([_call("some-new-model")]) == pytest.approx(12.0)
