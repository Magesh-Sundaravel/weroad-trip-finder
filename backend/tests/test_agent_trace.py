import asyncio

import anthropic
import httpx2
import pytest
from anthropic.types import Usage

from agent import Agent, ChatRequest, TurnResult, build_agent, run_turn
from catalog import Catalog, load_catalog
from config import Settings
from search import SearchState
from tests.fake_llm import ScriptedClient, reply, text, tool_use
from tests.test_search import REAL_DATA, TODAY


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


def test_the_turn_keeps_its_llm_and_tool_calls_in_memory(catalog: Catalog) -> None:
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

    assert result.degraded_reason is None
    assert result.response.state.min_days == 5
    bad, good = result.tool_calls
    assert (bad.name, bad.arguments, bad.is_error) == (
        "update_search_state",
        {"set": {"colour": "blue"}},
        True,
    )
    assert bad.error is not None
    assert "Unknown field in set: colour" in bad.error
    assert (good.is_error, good.error) == (False, None)
    assert good.arguments == {"set": {"min_days": 5}}
    assert all(c.duration_ms >= 0 for c in result.tool_calls)

    first, second = result.llm_calls
    assert (first.stop_reason, second.stop_reason) == ("tool_use", "end_turn")
    assert (first.model, second.model) == (
        "claude-haiku-5-5",
        "claude-haiku-5-5-20261201",
    )
    assert (second.input_tokens, second.output_tokens) == (200, 30)
    assert (second.cache_read_tokens, second.cache_write_tokens) == (3_500, 100)
    assert all(c.latency_ms >= 0 for c in result.llm_calls)


def test_a_model_without_a_local_price_still_starts(catalog: Catalog) -> None:
    # Langfuse prices the model; there is no local price table to fail on.
    agent = build_agent(catalog, Settings(_env_file=None, llm_model="claude-new-9"))
    client = ScriptedClient(reply(text("Hello."), model="claude-new-9"))

    assert run(agent, client).response.message == "Hello."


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
def test_a_degraded_turn_keeps_its_reason_and_llm_calls(
    catalog: Catalog, script: list, reason: str, llm_calls: int
) -> None:
    agent = build_agent(catalog, Settings(_env_file=None))

    result = run(agent, ScriptedClient(*script))

    assert (result.response.degraded, result.degraded_reason) == (True, reason)
    # Calls that returned, refusals and truncations included, are kept.
    assert len(result.llm_calls) == llm_calls
    assert sum(c.output_tokens for c in result.llm_calls) == 20 * llm_calls
