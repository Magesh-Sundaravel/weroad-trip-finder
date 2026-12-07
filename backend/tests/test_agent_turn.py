import asyncio
import json

import pytest

from agent import ChatRequest, build_agent, run_turn
from catalog import load_catalog
from config import Settings
from search import SearchState, search
from search.response import build_response
from tests.fake_llm import ScriptedClient, reply, text, tool_use
from tests.test_search import REAL_DATA, TODAY


@pytest.fixture(scope="module")
def agent():
    return build_agent(load_catalog(REAL_DATA), Settings(_env_file=None))


def turn(agent, client, message="hi", state=None, history=()):
    request = ChatRequest(
        state=state or SearchState(), history=list(history), message=message
    )
    return asyncio.run(run_turn(agent, request, client=client, today=TODAY)).response


def _tool_results(request: dict) -> list[dict]:
    return request["messages"][-1]["content"]


def test_valid_set_patch_changes_state_and_results_match_its_search(agent) -> None:
    client = ScriptedClient(
        reply(tool_use("update_search_state", {"set": {"max_price": 1500}})),
        reply(text("Here are trips under €1,500.")),
    )

    response = turn(agent, client, "under €1,500")

    assert response.state.max_price == 1500
    expected = build_response(
        response.state, search(response.state, agent.catalog, TODAY)
    )
    assert response.results == expected.results
    assert response.total_trips == expected.total_trips
    assert response.message == "Here are trips under €1,500."
    assert response.degraded is False
    assert response.turn_id


@pytest.mark.parametrize(
    ("bad_set", "problem", "valid_option"),
    [
        ({"destinations": ["Atlantis"]}, "Unknown destination: Atlantis", "Japan"),
        (
            {"date_from": "2026-12-10", "date_to": "2026-12-01"},
            "date_from must not be after date_to",
            None,
        ),
        ({"date_mode": "around"}, "date_mode", "'fit' or 'start'"),
        ({"colour": "blue"}, "Unknown field in set: colour", "max_price"),
    ],
)
def test_invalid_patch_is_a_tool_error_and_the_retry_succeeds(
    agent, bad_set: dict, problem: str, valid_option: str | None
) -> None:
    start = SearchState(max_price=2000)
    client = ScriptedClient(
        reply(tool_use("update_search_state", {"set": bad_set})),
        reply(tool_use("update_search_state", {"set": {"destinations": ["Japan"]}})),
        reply(text("Japan it is.")),
    )

    response = turn(agent, client, state=start)

    [error] = _tool_results(client.requests[1])
    assert error["is_error"] is True
    assert "state is unchanged" in error["content"]
    assert problem in error["content"]
    if valid_option:
        assert valid_option in error["content"]
    [ok] = _tool_results(client.requests[2])
    assert ok["is_error"] is False
    assert json.loads(ok["content"])["state"]["max_price"] == 2000
    assert response.state == SearchState(max_price=2000, destinations=["Japan"])


def test_failed_patch_leaves_the_state_unchanged(agent) -> None:
    start = SearchState(destinations=["Japan"])
    client = ScriptedClient(
        reply(
            tool_use(
                "update_search_state",
                {"set": {"max_price": 900, "destinations": ["Atlantis"]}},
            )
        ),
        reply(text("Sorry.")),
    )

    response = turn(agent, client, state=start)

    assert response.state == start


def test_tool_result_summarizes_the_search(agent) -> None:
    client = ScriptedClient(
        reply(tool_use("update_search_state", {"set": {"destinations": ["Japan"]}})),
        reply(text("ok")),
    )

    turn(agent, client)

    summary = json.loads(_tool_results(client.requests[1])[0]["content"])["results"]
    assert summary["total_trips"] >= 1
    assert summary["total_departures"] >= len(summary["trips"])
    first = summary["trips"][0]
    assert set(first) == {"id", "title", "destination", "days", "departures"}
    assert first["destination"] == "Japan"
    assert 1 <= len(first["departures"]) <= 3
    assert summary["alternatives"] == []
    assert summary["no_results"] is None


def test_rule_5_results_come_only_from_search_not_the_model_text(agent) -> None:
    state = SearchState(destinations=["Japan"])
    invented = "Book 'Atlantis Deluxe' on 2026-11-01 for €49, 30 seats left!"
    client = ScriptedClient(reply(text(invented)))

    response = turn(agent, client, state=state)

    expected = build_response(state, search(state, agent.catalog, TODAY))
    assert response.message == invented
    assert response.results == expected.results
    assert response.alternatives == expected.alternatives
    assert all("Atlantis" not in r.title for r in response.results)
    assert all(d.price_eur != 49 for r in response.results for d in r.departures)


def test_unknown_tool_is_a_tool_error(agent) -> None:
    client = ScriptedClient(
        reply(tool_use("book_trip", {"id": 1})),
        reply(text("I can't book.")),
    )

    turn(agent, client)

    [error] = _tool_results(client.requests[1])
    assert error["is_error"] is True
    assert "update_search_state" in error["content"]


def test_several_tool_calls_run_in_order_and_return_in_one_message(agent) -> None:
    client = ScriptedClient(
        reply(
            tool_use("update_search_state", {"set": {"max_price": 3000}}, id="a"),
            tool_use("update_search_state", {"set": {"max_days": 10}}, id="b"),
        ),
        reply(text("done")),
    )

    response = turn(agent, client)

    assert [r["tool_use_id"] for r in _tool_results(client.requests[1])] == ["a", "b"]
    assert response.state == SearchState(max_price=3000, max_days=10)


def test_request_sends_only_the_last_10_turns_of_text_then_today_and_state(
    agent,
) -> None:
    history = [
        {"role": role, "text": f"{role} {i}"}
        for i in range(12)
        for role in ("user", "assistant")
    ]
    state = SearchState(destinations=["Japan"])
    client = ScriptedClient(reply(text("ok")))

    turn(agent, client, "cheaper please", state=state, history=history)

    messages = client.requests[0]["messages"]
    assert messages[:-1] == [
        {"role": h["role"], "content": h["text"]} for h in history[-20:]
    ]
    new = messages[-1]
    assert new["role"] == "user"
    assert new["content"].startswith(
        f"Demo today: 2026-10-16\nCurrent search state: {state.model_dump_json()}"
    )
    assert new["content"].endswith("cheaper please")


def test_history_starts_with_a_user_message(agent) -> None:
    history = [
        {"role": "assistant", "text": "Hi! How can I help?"},
        {"role": "user", "text": "Japan"},
        {"role": "assistant", "text": "Here you go."},
    ]
    client = ScriptedClient(reply(text("ok")))

    turn(agent, client, history=history)

    roles = [m["role"] for m in client.requests[0]["messages"]]
    assert roles == ["user", "assistant", "user"]


def test_request_uses_settings_auto_tool_choice_and_caches_tools_and_system(
    agent,
) -> None:
    client = ScriptedClient(reply(text("ok")))

    turn(agent, client)

    request = client.requests[0]
    assert request["model"] == "claude-haiku-5-5"
    assert request["output_config"] == {"effort": "low"}
    assert request["tool_choice"] == {"type": "auto"}
    assert request["cache_control"] == {"type": "ephemeral"}
    [system] = request["system"]
    assert system["cache_control"] == {"type": "ephemeral"}
    assert system["text"] == agent.system_prompt
    assert "thinking" not in request
    assert request["tools"] == agent.tools
    assert "update_search_state" in [t["name"] for t in request["tools"]]


def test_within_a_turn_model_responses_are_sent_back_unchanged(agent) -> None:
    first = reply(
        text("Let me update that."),
        tool_use("update_search_state", {"set": {"max_price": 1500}}),
    )
    client = ScriptedClient(first, reply(text("ok")))

    turn(agent, client)

    assert client.requests[1]["messages"][-2] == first.to_param()


def _patch_turn(agent, patch: dict, start: SearchState):
    client = ScriptedClient(
        reply(tool_use("update_search_state", patch)), reply(text("ok"))
    )
    response = turn(agent, client, state=start)
    [result] = _tool_results(client.requests[1])
    return response, result


@pytest.mark.parametrize(
    ("start", "patch", "expected"),
    [
        (
            SearchState(destinations=["Japan"]),
            {"add": {"destinations": ["Vietnam"]}},
            SearchState(destinations=["Japan", "Vietnam"]),
        ),
        (
            SearchState(destinations=["Japan", "Vietnam"], max_price=2000),
            {"remove": {"destinations": ["Japan"]}},
            SearchState(destinations=["Vietnam"], max_price=2000),
        ),
        (
            SearchState(destinations=["Japan"], max_price=1500, max_days=8),
            {"clear": ["max_price", "max_days"]},
            SearchState(destinations=["Japan"]),
        ),
        (
            SearchState(destinations=["Japan"], max_price=1500),
            {
                "set": {"destinations": ["Japan", "Korea"], "max_price": 900},
                "add": {"destinations": ["Vietnam", "Indonesia"]},
                "remove": {"destinations": ["Japan", "Indonesia"]},
                "clear": ["max_price"],
            },
            SearchState(destinations=["Korea", "Vietnam"]),
        ),
    ],
    ids=["add", "remove", "clear", "set-add-remove-clear-in-order"],
)
def test_patch_operations_give_the_expected_state(
    agent, start: SearchState, patch: dict, expected: SearchState
) -> None:
    response, result = _patch_turn(agent, patch, start)

    assert result["is_error"] is False
    assert response.state == expected


@pytest.mark.parametrize(
    ("patch", "problem", "valid_option"),
    [
        ({"remove": {"destinations": ["Peru"]}}, "Peru is not set", "Japan"),
        ({"add": {"max_price": [100]}}, "max_price", "travel_types"),
        ({"clear": ["colour"]}, "colour", "max_price"),
        ({"set": {"moods": {"relax": "extreme"}}}, "extreme", "strong"),
        ({"set": {"moods": {"relax": 60}}}, "60", "some"),
        ({"set": {"moods": {"spooky": "some"}}}, "Unknown mood: spooky", "culture"),
        (
            {"set": {"date_from": "2026-09-01", "date_to": "2026-10-01"}},
            "ends before Demo today",
            "2026-10-16",
        ),
        ({"undo": ["max_price"]}, "undo", "remove"),
    ],
)
def test_invalid_operation_is_a_tool_error_and_keeps_the_state(
    agent, patch: dict, problem: str, valid_option: str
) -> None:
    start = SearchState(destinations=["Japan"], max_price=2000)

    response, result = _patch_turn(agent, patch, start)

    assert result["is_error"] is True
    assert "state is unchanged" in result["content"]
    assert problem in result["content"]
    assert valid_option in result["content"]
    assert response.state == start


def test_mood_levels_map_to_minimum_scores(agent) -> None:
    response, _ = _patch_turn(
        agent,
        {"set": {"moods": {"relax": "strong", "culture": "some"}}},
        SearchState(),
    )

    assert response.state.moods == {"relax": 60, "culture": 40}


def test_search_trips_searches_the_current_state_and_ignores_a_model_state(
    agent,
) -> None:
    start = SearchState(destinations=["Japan"])
    client = ScriptedClient(
        reply(tool_use("search_trips", {"state": {"destinations": ["Vietnam"]}})),
        reply(text("ok")),
    )

    response = turn(agent, client, state=start)

    [result] = _tool_results(client.requests[1])
    assert result["is_error"] is False
    summary = json.loads(result["content"])
    assert summary["total_trips"] >= 1
    assert {t["destination"] for t in summary["trips"]} == {"Japan"}
    assert response.state == start
