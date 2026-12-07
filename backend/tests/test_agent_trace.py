import asyncio
import json
from datetime import UTC, datetime
from pathlib import Path

import anthropic
import httpx2
import pytest
from anthropic.types import Usage
from fastapi.testclient import TestClient

from agent import Agent, ChatRequest, TurnResult, build_agent, run_turn
from api.deps import get_llm_client
from catalog import Catalog, load_catalog
from config import Settings, get_settings
from main import app
from search import SearchState
from tests.fake_llm import ScriptedClient, reply, text, tool_use
from tests.test_search import REAL_DATA, TODAY

FIXED_USAGE = Usage(
    input_tokens=2_000,
    output_tokens=500,
    cache_read_input_tokens=10_000,
    cache_creation_input_tokens=4_000,
)


@pytest.fixture(scope="module")
def catalog() -> Catalog:
    return load_catalog(REAL_DATA)


def run(
    agent: Agent,
    client: ScriptedClient,
    message: str = "hi",
    state: SearchState | None = None,
) -> TurnResult:
    request = ChatRequest(state=state or SearchState(), message=message)
    return asyncio.run(run_turn(agent, request, client=client, today=TODAY))


@pytest.mark.parametrize(
    ("model", "expected_usd"),
    [
        # 2000*0.10 + 500*0.50 + 10000*0.01 + 4000*0.125 = 1050 USD/MTok-units
        ("claude-haiku-5-5", 0.00105),
        # 2000*2 + 500*10 + 10000*0.10 + 4000*2.50 = 20000
        ("claude-sonnet-5-5", 0.02),
    ],
)
def test_cost_from_a_fixed_usage_matches_the_hand_computed_usd(
    catalog: Catalog, model: str, expected_usd: float
) -> None:
    agent = build_agent(catalog, Settings(_env_file=None, llm_model=model))
    client = ScriptedClient(reply(text("Hello."), model=model, usage=FIXED_USAGE))

    trace = run(agent, client).trace

    assert trace.totals.cost_usd == pytest.approx(expected_usd)


@pytest.mark.parametrize(
    ("answered_model", "expected_usd"),
    [
        # Priced from the model that answered: Sonnet's prices (see above).
        ("claude-sonnet-5-5", 0.02),
        # Not in the price table: fall back to the requested model, Haiku.
        ("claude-unpriced-9", 0.00105),
    ],
)
def test_cost_uses_the_answering_model_else_the_requested_one(
    catalog: Catalog, answered_model: str, expected_usd: float
) -> None:
    agent = build_agent(catalog, Settings(_env_file=None, llm_model="claude-haiku-5-5"))
    client = ScriptedClient(
        reply(text("Hello."), model=answered_model, usage=FIXED_USAGE)
    )

    trace = run(agent, client).trace

    assert trace.totals.cost_usd == pytest.approx(expected_usd)


def test_unknown_llm_model_fails_at_startup_with_a_clear_message(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("LLM_MODEL", "claude-unknown-9")
    get_settings.cache_clear()
    try:
        with pytest.raises(ValueError, match="Unknown LLM_MODEL 'claude-unknown-9'"):
            with TestClient(app):
                pass
    finally:
        get_settings.cache_clear()


def test_trace_records_every_field_of_the_turn(catalog: Catalog) -> None:
    agent = build_agent(catalog, Settings(_env_file=None))
    start = SearchState(destinations=["Japan"], max_price=100)
    client = ScriptedClient(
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

    result = run(agent, client, message="at least 5 days", state=start)
    trace, response = result.trace, result.response

    assert trace.turn_id == response.turn_id
    assert trace.source == "test"
    assert trace.run_id
    assert trace.timestamp.tzinfo is not None
    assert trace.prompt_version == "v1"
    assert trace.requested_model == "claude-haiku-5-5"
    assert trace.answered_model == "claude-haiku-5-5-20261201"
    assert trace.effort == "low"
    assert trace.user_message == "at least 5 days"
    assert trace.state_before == start
    assert trace.state_after == response.state
    assert trace.state_after.min_days == 5

    bad, good = trace.tool_calls
    assert (bad.name, bad.arguments, bad.is_error) == (
        "update_search_state",
        {"set": {"colour": "blue"}},
        True,
    )
    assert "Unknown field in set: colour" in bad.error
    assert (good.is_error, good.error) == (False, None)
    assert good.arguments == {"set": {"min_days": 5}}
    assert all(c.duration_ms >= 0 for c in trace.tool_calls)

    first, second = trace.llm_calls
    assert (first.stop_reason, second.stop_reason) == ("tool_use", "end_turn")
    assert (first.model, second.model) == (
        "claude-haiku-5-5",
        "claude-haiku-5-5-20261201",
    )
    assert (second.input_tokens, second.output_tokens) == (200, 30)
    assert (second.cache_read_tokens, second.cache_write_tokens) == (3_500, 100)
    assert all(c.latency_ms >= 0 for c in trace.llm_calls)

    assert trace.result_trip_ids == [t.id for t in response.results]
    assert trace.alternative_labels == [a.label for a in response.alternatives]
    assert trace.alternative_labels
    assert (trace.degraded, trace.degraded_reason) == (False, None)

    totals = trace.totals
    assert (totals.input_tokens, totals.output_tokens) == (1_200, 80)
    assert (totals.cache_read_tokens, totals.cache_write_tokens) == (6_500, 100)
    # (1200*0.10 + 80*0.50 + 6500*0.01 + 100*0.125) / 1e6
    assert totals.cost_usd == pytest.approx(0.0002375)
    assert totals.latency_ms >= max(c.latency_ms for c in trace.llm_calls)


def test_each_chat_turn_appends_one_trace_line_matching_its_turn_id(
    trace_dir: Path,
) -> None:
    fake = ScriptedClient(reply(text("One.")), reply(text("Two.")))
    app.dependency_overrides[get_llm_client] = lambda: fake
    try:
        with TestClient(app) as http:
            body = {"state": {}, "message": "hi"}
            ids = [http.post("/chat", json=body).json()["turn_id"] for _ in range(2)]
    finally:
        app.dependency_overrides.clear()

    [daily] = trace_dir.iterdir()
    assert daily.name == f"{datetime.now(UTC).date().isoformat()}.jsonl"
    lines = [json.loads(line) for line in daily.read_text().splitlines()]
    assert [line["turn_id"] for line in lines] == ids
    assert {line["source"] for line in lines} == {"test"}
    assert len({line["run_id"] for line in lines}) == 1
    assert lines[0]["user_message"] == "hi"
    assert lines[0]["totals"]["cost_usd"] > 0


_REQUEST = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")
_LOOPING = reply(tool_use("update_search_state", {"set": {"max_price": 1500}}))


@pytest.mark.parametrize(
    ("script", "reason", "llm_calls"),
    [
        pytest.param([_LOOPING] * 5, "loop_cap", 5, id="loop_cap"),
        pytest.param(
            [_LOOPING, anthropic.APIConnectionError(request=_REQUEST)],
            "api_error",
            1,
            id="api_error",
        ),
        pytest.param([reply(stop_reason="refusal")], "refusal", 1, id="refusal"),
        pytest.param(
            [reply(text("trunc"), stop_reason="max_tokens")],
            "max_tokens",
            1,
            id="max_tokens",
        ),
    ],
)
def test_trace_records_a_degraded_turn_and_its_reason(
    catalog: Catalog, script: list, reason: str, llm_calls: int
) -> None:
    agent = build_agent(catalog, Settings(_env_file=None))

    result = run(agent, ScriptedClient(*script))

    assert (result.trace.degraded, result.trace.degraded_reason) == (True, reason)
    # Calls that returned, refusals and truncations included, are traced and costed.
    assert len(result.trace.llm_calls) == llm_calls
    assert result.trace.totals.output_tokens == 20 * llm_calls
    assert result.trace.totals.cost_usd > 0
