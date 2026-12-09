import asyncio
from datetime import date
from typing import Any

import anthropic
import httpx2
import pytest
from anthropic.types import Message, Usage
from fastapi.testclient import TestClient
from pydantic import SecretStr

from agent import Agent, ChatRequest, TurnResult, build_agent, run_turn
from api.deps import get_langfuse, get_llm_client
from catalog import load_catalog
from config import Settings
from main import app
from observability.tracing import build_langfuse, langfuse_enabled, langfuse_keys_set
from search import SearchState
from tests.fake_llm import ScriptedClient, reply, text, tool_use
from tests.test_search import REAL_DATA, TODAY


def _settings(source: str, public: str | None, secret: str | None) -> Settings:
    return Settings(
        _env_file=None,
        trace_source=source,
        langfuse_public_key=public,
        langfuse_secret_key=SecretStr(secret) if secret is not None else None,
    )


@pytest.mark.parametrize(
    ("source", "public", "secret", "enabled"),
    [
        pytest.param("test", "pk-lf-1", "sk-lf-1", False, id="test-source-with-keys"),
        pytest.param("dev", None, None, False, id="keys-missing"),
        pytest.param("dev", "pk-lf-1", None, False, id="secret-missing"),
        pytest.param("eval", "", "", False, id="keys-empty"),
        pytest.param("dev", "pk-lf-1", "sk-lf-1", True, id="dev-with-keys"),
        pytest.param("eval", "pk-lf-1", "sk-lf-1", True, id="eval-with-keys"),
    ],
)
def test_tracing_is_on_only_with_both_keys_outside_tests(
    source: str, public: str | None, secret: str | None, enabled: bool
) -> None:
    assert langfuse_enabled(_settings(source, public, secret)) is enabled


@pytest.mark.parametrize(
    ("public", "secret", "keys_set"),
    [
        pytest.param(None, None, False, id="keys-missing"),
        pytest.param("pk-lf-1", None, False, id="secret-missing"),
        pytest.param("pk-lf-1", "", False, id="secret-empty"),
        pytest.param("", "sk-lf-1", False, id="public-empty"),
        pytest.param("pk-lf-1", "sk-lf-1", True, id="both-keys"),
    ],
)
def test_keys_are_set_only_when_both_are_non_empty(
    public: str | None, secret: str | None, keys_set: bool
) -> None:
    # The trace source doesn't matter: the price script runs with any source.
    assert langfuse_keys_set(_settings("test", public, secret)) is keys_set


def test_a_disabled_factory_builds_no_client() -> None:
    assert build_langfuse(_settings("test", "pk-lf-1", "sk-lf-1")) is None


class FakeObservation:
    """Records what the turn sends to one Langfuse observation."""

    def __init__(self, **fields: Any) -> None:
        self.fields = fields
        self.children: list[FakeObservation] = []
        self.ended = False

    def start_observation(self, **fields: Any) -> "FakeObservation":
        child = FakeObservation(**fields)
        self.children.append(child)
        return child

    def update(self, **fields: Any) -> None:
        self.fields.update(fields)

    def end(self) -> None:
        self.ended = True


class FakeLangfuse:
    """Stands in for the Langfuse client; never exports anything."""

    def __init__(self) -> None:
        self.roots: list[FakeObservation] = []

    def start_observation(self, **fields: Any) -> FakeObservation:
        root = FakeObservation(**fields)
        self.roots.append(root)
        return root


@pytest.fixture(scope="module")
def agent() -> Agent:
    return build_agent(load_catalog(REAL_DATA), Settings(_env_file=None))


def _run(
    agent: Agent,
    langfuse: Any,
    *script: Message | Exception,
    message: str = "hi",
    state: SearchState | None = None,
) -> TurnResult:
    request = ChatRequest(state=state or SearchState(), message=message)
    client = ScriptedClient(*script)
    return asyncio.run(
        run_turn(agent, request, client=client, today=TODAY, langfuse=langfuse)
    )


_TOOLS_THEN_TEXT = (
    reply(
        tool_use("update_search_state", {"set": {"colour": "blue"}}),
        tool_use("update_search_state", {"set": {"min_days": 5}}),
        usage=Usage(
            input_tokens=1_000,
            output_tokens=50,
            cache_read_input_tokens=3_000,
            cache_creation_input_tokens=0,
        ),
    ),
    reply(
        text("Nothing that cheap; here are alternatives."),
        model="claude-haiku-5-5-20261201",
        usage=Usage(
            input_tokens=200,
            output_tokens=30,
            cache_read_input_tokens=3_500,
            cache_creation_input_tokens=100,
        ),
    ),
)
_JAPAN_IN_AUGUST = SearchState(
    destinations=["Japan"],
    date_from=date(2027, 8, 1),
    date_to=date(2027, 8, 31),
    date_mode="start",
)


def _children(root: FakeObservation, as_type: str) -> list[FakeObservation]:
    return [c for c in root.children if c.fields["as_type"] == as_type]


def test_each_llm_call_is_a_generation_with_the_undated_model_and_usage(
    agent: Agent,
) -> None:
    langfuse = FakeLangfuse()

    _run(agent, langfuse, *_TOOLS_THEN_TEXT, state=_JAPAN_IN_AUGUST)

    [root] = langfuse.roots
    generations = _children(root, "generation")
    assert [g.ended for g in generations] == [True, True]
    first, second = (g.fields for g in generations)
    # Langfuse's built-in prices match the undated id only; keep the answered one.
    assert (first["model"], second["model"]) == ("claude-haiku-5-5",) * 2
    assert second["metadata"] == {
        "answered_model": "claude-haiku-5-5-20261201",
        "stop_reason": "end_turn",
    }
    assert first["metadata"]["stop_reason"] == "tool_use"
    assert second["usage_details"] == {
        "input": 200,
        "output": 30,
        "cache_read_input_tokens": 3_500,
        "cache_creation_input_tokens": 100,
    }


def test_each_tool_call_is_an_observation_and_a_rejected_one_is_an_error(
    agent: Agent,
) -> None:
    langfuse = FakeLangfuse()

    _run(agent, langfuse, *_TOOLS_THEN_TEXT, state=_JAPAN_IN_AUGUST)

    [root] = langfuse.roots
    bad, good = _children(root, "tool")
    assert (bad.ended, good.ended) == (True, True)
    assert bad.fields["name"] == "update_search_state"
    assert bad.fields["input"] == {"set": {"colour": "blue"}}
    assert bad.fields["level"] == "ERROR"
    assert "Unknown field in set: colour" in bad.fields["status_message"]
    assert bad.fields["output"]["is_error"] is True
    assert "Unknown field in set: colour" in bad.fields["output"]["error"]
    assert good.fields["input"] == {"set": {"min_days": 5}}
    assert good.fields["output"] == {"is_error": False, "error": None}
    assert "level" not in good.fields


def test_the_turn_span_carries_the_turn_input_output_and_metadata(
    agent: Agent,
) -> None:
    langfuse = FakeLangfuse()

    result = _run(
        agent,
        langfuse,
        *_TOOLS_THEN_TEXT,
        message="at least 5 days",
        state=_JAPAN_IN_AUGUST,
    )

    [root] = langfuse.roots
    response = result.response
    assert (root.fields["name"], root.ended) == ("chat-turn", True)
    assert root.fields["input"] == {
        "message": "at least 5 days",
        "state_before": _JAPAN_IN_AUGUST.model_dump(mode="json"),
    }
    assert root.fields["output"] == {
        "message": "Nothing that cheap; here are alternatives.",
        "state_after": response.state.model_dump(mode="json"),
    }
    assert root.fields["output"]["state_after"]["min_days"] == 5
    metadata = root.fields["metadata"]
    assert response.alternatives
    assert metadata == {
        "turn_id": response.turn_id,
        "prompt_version": "v10",
        "requested_model": "claude-haiku-5-5",
        "answered_model": "claude-haiku-5-5-20261201",
        "effort": "low",
        "result_trip_ids": [t.id for t in response.results],
        "alternative_labels": [a.label for a in response.alternatives],
        "degraded": False,
        "degraded_reason": None,
    }


_REQUEST = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")
_LOOPING = reply(tool_use("update_search_state", {"set": {"max_price": 1500}}))


@pytest.mark.parametrize(
    ("script", "reason"),
    [
        pytest.param([_LOOPING] * 5, "loop_cap", id="loop_cap"),
        pytest.param(
            [_LOOPING, anthropic.APIConnectionError(request=_REQUEST)],
            "api_error",
            id="api_error",
        ),
        pytest.param([reply(stop_reason="refusal")], "refusal", id="refusal"),
        pytest.param(
            [reply(text("trunc"), stop_reason="max_tokens")],
            "max_tokens",
            id="max_tokens",
        ),
    ],
)
def test_a_degraded_turn_traces_its_reason(
    agent: Agent, script: list, reason: str
) -> None:
    langfuse = FakeLangfuse()

    _run(agent, langfuse, *script)

    [root] = langfuse.roots
    assert root.fields["metadata"]["degraded"] is True
    assert root.fields["metadata"]["degraded_reason"] == reason
    assert all(c.ended for c in root.children)


def test_an_llm_call_that_fails_is_an_error_generation(agent: Agent) -> None:
    langfuse = FakeLangfuse()

    _run(agent, langfuse, _LOOPING, anthropic.APIConnectionError(request=_REQUEST))

    [root] = langfuse.roots
    # Two calls were made; only the first returned a response.
    ok, failed = _children(root, "generation")
    assert "level" not in ok.fields
    assert failed.fields["level"] == "ERROR"
    assert "Connection error" in failed.fields["status_message"]


class BrokenLangfuse:
    """A Langfuse client that fails on every call."""

    def start_observation(self, **fields: Any) -> None:
        raise RuntimeError("Langfuse is down")


class BrokenObservation(FakeObservation):
    """An observation that starts but fails to update or end."""

    def start_observation(self, **fields: Any) -> "BrokenObservation":
        return BrokenObservation(**fields)

    def update(self, **fields: Any) -> None:
        raise RuntimeError("Langfuse is down")


class HalfBrokenLangfuse:
    def start_observation(self, **fields: Any) -> BrokenObservation:
        return BrokenObservation(**fields)


@pytest.mark.parametrize("langfuse", [BrokenLangfuse(), HalfBrokenLangfuse()])
def test_a_langfuse_failure_never_fails_the_turn(agent: Agent, langfuse: Any) -> None:
    result = _run(agent, langfuse, *_TOOLS_THEN_TEXT, state=_JAPAN_IN_AUGUST)

    assert result.degraded_reason is None
    assert result.response.message == "Nothing that cheap; here are alternatives."
    assert result.response.state.min_days == 5


def test_a_langfuse_failure_never_fails_a_chat_request() -> None:
    fake = ScriptedClient(*_TOOLS_THEN_TEXT)
    app.dependency_overrides[get_llm_client] = lambda: fake
    app.dependency_overrides[get_langfuse] = BrokenLangfuse
    try:
        with TestClient(app) as http:
            response = http.post("/chat", json={"state": {}, "message": "5 days+"})
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    assert response.json()["degraded"] is False
    assert response.json()["state"]["min_days"] == 5
