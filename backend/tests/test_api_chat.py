from collections.abc import Iterator
from datetime import date

import anthropic
import httpx2
import pytest
from anthropic.types import Message
from fastapi.testclient import TestClient

from agent import DEGRADED_MESSAGE
from api.deps import get_llm_client
from main import app
from tests.fake_llm import ScriptedClient, reply, text, tool_use
from tests.test_api_search import _departures
from tests.test_search import TODAY


@pytest.fixture
def client() -> Iterator[TestClient]:
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


def _script(*replies: Message | Exception) -> ScriptedClient:
    fake = ScriptedClient(*replies)
    app.dependency_overrides[get_llm_client] = lambda: fake
    return fake


def test_chat_returns_the_contract(client: TestClient) -> None:
    fake = _script(
        reply(tool_use("update_search_state", {"set": {"max_price": 1500}})),
        reply(text("Here are trips under €1,500.")),
    )

    response = client.post(
        "/chat",
        json={
            "state": {"destinations": ["Japan", "Vietnam"]},
            "history": [
                {"role": "user", "text": "Asia please"},
                {"role": "assistant", "text": "Sure."},
            ],
            "message": "under €1,500",
        },
    )

    assert response.status_code == 200
    body = response.json()
    assert set(body) == {
        "message",
        "state",
        "results",
        "total_trips",
        "total_departures",
        "alternatives",
        "closest",
        "no_results",
        "suggestions",
        "degraded",
        "turn_id",
    }
    assert body["message"] == "Here are trips under €1,500."
    assert body["state"]["max_price"] == 1500
    assert body["state"]["destinations"] == ["Japan", "Vietnam"]
    assert body["degraded"] is False
    assert body["turn_id"]
    assert len(fake.requests) == 2
    for trip in body["results"]:
        assert all(d["price_eur"] <= 1500 for d in trip["departures"])


@pytest.mark.parametrize(
    "state",
    [
        {},
        # Zero strict results, so the body carries alternatives instead.
        {"destinations": ["Japan"], "date_from": "2026-10-17", "date_to": "2026-10-20"},
    ],
)
def test_rule_1_only_bookable_departures_anywhere_in_the_chat_response(
    client: TestClient, state: dict
) -> None:
    _script(reply(text("Here you go.")))

    body = client.post("/chat", json={"state": state, "message": "hi"}).json()

    departures = _departures(body)
    assert departures
    for d in departures:
        assert d["sales_status"] not in {"SOLD_OUT", "NOT_AVAILABLE", "WAITING_LIST"}
        assert d["seats_left"] > 0
        assert date.fromisoformat(d["start_date"]) >= TODAY


@pytest.mark.parametrize(
    ("state", "message"),
    [
        (
            {"date_from": "2026-12-10", "date_to": "2026-12-01"},
            "date_from must not be after date_to",
        ),
        ({"destinations": ["Atlantis"]}, "Unknown destination: Atlantis"),
        ({"colour": "blue"}, "Extra inputs are not permitted"),
    ],
)
def test_invalid_state_returns_422_without_calling_the_model(
    client: TestClient, state: dict, message: str
) -> None:
    fake = _script()

    response = client.post("/chat", json={"state": state, "message": "hi"})

    assert response.status_code == 422
    assert message in response.text
    assert fake.requests == []


def test_degraded_chat_is_200_with_results_for_the_last_valid_state(
    client: TestClient,
) -> None:
    request = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")
    _script(
        reply(tool_use("update_search_state", {"set": {"max_price": 1500}})),
        anthropic.APIConnectionError(request=request),
    )

    response = client.post(
        "/chat", json={"state": {"destinations": ["Japan"]}, "message": "cheaper"}
    )

    assert response.status_code == 200
    body = response.json()
    assert body["degraded"] is True
    assert body["message"] == DEGRADED_MESSAGE
    assert body["state"]["destinations"] == ["Japan"]
    assert body["state"]["max_price"] == 1500
    search_body = client.post("/search", json={"state": body["state"]}).json()
    assert body["results"] == search_body["results"]
    assert body["total_trips"] == search_body["total_trips"]
