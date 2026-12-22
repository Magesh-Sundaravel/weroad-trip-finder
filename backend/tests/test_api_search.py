from collections.abc import Iterator
from datetime import date

import pytest
from fastapi.testclient import TestClient

from api.deps import get_catalog, get_llm_client
from config import get_settings
from main import app
from tests.fake_llm import ScriptedClient
from tests.test_search import TODAY, catalog_of, dep, trip


@pytest.fixture
def client() -> Iterator[TestClient]:
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


def test_search_returns_the_contract(client: TestClient) -> None:
    response = client.post("/search", json={"state": {"destinations": ["Japan"]}})

    assert response.status_code == 200
    body = response.json()
    assert set(body) == {
        "state",
        "results",
        "total_trips",
        "total_departures",
        "alternatives",
        "closest",
        "no_results",
        "suggestions",
    }
    assert body["state"]["destinations"] == ["Japan"]
    assert body["results"]
    assert all(r["destination"] == "Japan" for r in body["results"])
    assert all(r["departures"] for r in body["results"])
    assert body["total_trips"] == len(body["results"])
    assert body["total_departures"] == sum(
        len(r["departures"]) for r in body["results"]
    )
    assert body["alternatives"] == []
    assert body["no_results"] is None
    assert body["suggestions"] == []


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
def test_invalid_state_returns_422_with_the_error(
    client: TestClient, state: dict, message: str
) -> None:
    response = client.post("/search", json={"state": state})

    assert response.status_code == 422
    assert message in response.text


def test_search_makes_no_llm_call(client: TestClient) -> None:
    fake = ScriptedClient()
    app.dependency_overrides[get_llm_client] = lambda: fake
    app.state.llm_client = fake

    response = client.post("/search", json={"state": {"destinations": ["Japan"]}})

    assert response.status_code == 200
    assert fake.requests == []


@pytest.fixture
def small_catalog_client(client: TestClient) -> TestClient:
    small = catalog_of(trip(1, [dep("a", start="2026-11-10")]))
    app.dependency_overrides[get_catalog] = lambda: small
    return client


def test_suggestions_are_the_alternative_labels(
    small_catalog_client: TestClient,
) -> None:
    state = {"date_from": "2026-12-01", "date_to": "2026-12-10", "max_price": 1500}

    body = small_catalog_client.post("/search", json={"state": state}).json()

    assert body["results"] == []
    labels = [a["label"] for a in body["alternatives"]]
    assert labels
    assert body["suggestions"] == labels
    assert body["alternatives"][0]["results"][0]["departures"][0]["id"] == "a"


def test_suggestions_name_each_removable_filter(
    small_catalog_client: TestClient,
) -> None:
    state = {"date_from": "2026-12-01", "date_to": "2026-12-10", "age": 60}

    body = small_catalog_client.post("/search", json={"state": state}).json()

    assert body["alternatives"] == []
    assert body["no_results"]["suggest_remove"] == ["dates", "age"]
    assert body["suggestions"] == ["Remove dates", "Remove age"]


def _departures(node: object) -> list[dict]:
    """Every departure-shaped object anywhere in a JSON body."""
    if isinstance(node, list):
        return [d for item in node for d in _departures(item)]
    if isinstance(node, dict):
        own = [node] if "sales_status" in node else []
        return own + [d for value in node.values() for d in _departures(value)]
    return []


@pytest.mark.parametrize(
    "state",
    [
        {},
        # Zero strict results, so the body carries alternatives instead.
        {"destinations": ["Japan"], "date_from": "2026-10-17", "date_to": "2026-10-20"},
        # A window that starts before Demo today, in both date modes.
        {"date_from": "2026-01-01", "date_to": "2026-12-31", "date_mode": "fit"},
        {"date_from": "2026-01-01", "date_to": "2026-12-31", "date_mode": "start"},
        {"continents": ["Asia"], "max_price": 1500},
        {"travelers": 6},
        # Only past dates: zero strict results, so alternatives are built.
        {"destinations": ["Japan"], "date_from": "2026-01-01", "date_to": "2026-01-10"},
    ],
)
def test_rule_1_only_bookable_departures_anywhere_in_the_response(
    client: TestClient, state: dict
) -> None:
    body = client.post("/search", json={"state": state}).json()

    departures = _departures(body)
    assert departures
    for d in departures:
        assert d["sales_status"] not in {"SOLD_OUT", "NOT_AVAILABLE", "WAITING_LIST"}
        assert d["seats_left"] > 0
        assert date.fromisoformat(d["start_date"]) >= TODAY


def test_demo_today_comes_from_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DEMO_TODAY", "2030-01-01")
    get_settings.cache_clear()
    try:
        with TestClient(app) as c:
            body = c.post("/search", json={"state": {}}).json()
    finally:
        get_settings.cache_clear()

    assert body["total_trips"] == 0
    assert body["results"] == []


def test_health_returns_200_once_started(client: TestClient) -> None:
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
