import pytest
from fastapi.testclient import TestClient

from api.deps import get_llm_client
from main import app
from tests.fake_llm import ScriptedClient, reply, text, tool_use


@pytest.fixture
def client():
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


def _script(*replies) -> ScriptedClient:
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
