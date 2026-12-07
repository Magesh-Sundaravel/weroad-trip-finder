import asyncio
import json

import pytest

from agent import Agent, ChatRequest, ChatResponse, build_agent, run_turn
from catalog import load_catalog
from config import Settings
from search import SearchState, search
from search.response import build_response
from tests.fake_llm import ScriptedClient, reply, text, tool_use
from tests.test_search import REAL_DATA, TODAY


@pytest.fixture(scope="module")
def agent() -> Agent:
    return build_agent(load_catalog(REAL_DATA), Settings(_env_file=None))


def turn(agent: Agent, client: ScriptedClient, state: SearchState) -> ChatResponse:
    request = ChatRequest(state=state, message="Which currency is used in Peru?")
    return asyncio.run(run_turn(agent, request, client=client, today=TODAY)).response


def _tool_result(client: ScriptedClient) -> dict:
    [result] = client.requests[1]["messages"][-1]["content"]
    return result


def test_answer_faq_returns_faqs_and_leaves_the_results_unchanged(agent: Agent) -> None:
    start = SearchState(destinations=["Peru"], max_price=2000)
    client = ScriptedClient(
        reply(
            tool_use(
                "answer_faq",
                {"question": "Which currency is used?", "destination": "Peru"},
            )
        ),
        reply(text("Peru uses the sol.")),
    )

    response = turn(agent, client, start)

    result = _tool_result(client)
    assert result["is_error"] is False
    faqs = json.loads(result["content"])["faqs"]
    assert faqs[0]["title"] == "Which currency is used in Peru?"
    assert "id" not in faqs[0]
    assert faqs[0]["url"].startswith("https://weroadsupport-travel.zendesk.com/")
    expected = build_response(start, search(start, agent.catalog, TODAY))
    assert response.state == start
    assert response.results == expected.results
    assert response.total_trips == expected.total_trips
    assert response.total_departures == expected.total_departures
    assert response.suggestions == expected.suggestions


def test_answer_faq_says_no_coverage_when_nothing_matches(agent: Agent) -> None:
    client = ScriptedClient(
        reply(tool_use("answer_faq", {"question": "Do you sell xylophones?"})),
        reply(text("The FAQs don't cover that.")),
    )

    turn(agent, client, SearchState())

    result = _tool_result(client)
    assert result["is_error"] is False
    assert "no coverage" in result["content"].lower()


def test_answer_faq_unknown_destination_is_a_tool_error(agent: Agent) -> None:
    client = ScriptedClient(
        reply(tool_use("answer_faq", {"question": "currency", "destination": "Mars"})),
        reply(text("Sorry.")),
    )

    turn(agent, client, SearchState())

    result = _tool_result(client)
    assert result["is_error"] is True
    assert "Mars" in result["content"]
    assert "Peru" in result["content"]


def test_turn_records_the_returned_faq_ids_on_the_tool_call(agent: Agent) -> None:
    client = ScriptedClient(
        reply(
            tool_use(
                "answer_faq",
                {"question": "Which currency is used?", "destination": "Peru"},
            )
        ),
        reply(text("Peru uses the sol.")),
    )
    request = ChatRequest(state=SearchState(), message="What currency in Peru?")

    result = asyncio.run(run_turn(agent, request, client=client, today=TODAY))

    [call] = result.tool_calls
    assert call.name == "answer_faq"
    assert call.faq_ids == [48]  # "Which currency is used in Peru?"


def test_no_coverage_records_no_faq_ids(agent: Agent) -> None:
    client = ScriptedClient(
        reply(tool_use("answer_faq", {"question": "Do you sell xylophones?"})),
        reply(text("The FAQs don't cover that.")),
    )
    request = ChatRequest(state=SearchState(), message="xylophones?")

    result = asyncio.run(run_turn(agent, request, client=client, today=TODAY))

    assert result.tool_calls[0].faq_ids == []


def test_answer_faq_is_strict_with_an_optional_sorted_destination_enum(
    agent: Agent,
) -> None:
    raw = json.loads((REAL_DATA / "trips.json").read_text())["travels"]
    tool = next(t for t in agent.tools if t["name"] == "answer_faq")
    schema = tool["input_schema"]

    assert tool["strict"] is True
    assert schema["required"] == ["question"]
    assert schema["additionalProperties"] is False
    assert schema["properties"]["destination"]["enum"] == sorted(
        {t["destination"] for t in raw}
    )


def test_prompt_tells_the_model_to_answer_only_from_faqs_with_the_url(
    agent: Agent,
) -> None:
    prompt = agent.system_prompt

    assert "answer_faq" in prompt
    assert "only from the FAQs" in prompt
    assert "url" in prompt
    assert "no coverage" in prompt
    assert "general knowledge" in prompt
