from datetime import date
from typing import Any

import pytest
from streamlit.testing.v1 import AppTest

from api_client import (
    AlternativeOut,
    ApiError,
    DepartureOut,
    NoResultsOut,
    RatingOut,
    SearchOut,
    TripOut,
)
from config import REPO_ROOT

APP = str(REPO_ROOT / "frontend" / "app.py")


def trip(
    title: str = "Japan Classic", departures: list[DepartureOut] | None = None
) -> TripOut:
    return TripOut(
        title=title,
        destination="Japan",
        number_of_days=9,
        rating=RatingOut(value=4.8, count=120),
        departures=departures
        if departures is not None
        else [
            DepartureOut(
                start_date=date(2026, 11, 3),
                end_date=date(2026, 11, 11),
                price_eur=1900,
                sales_status="CONFIRMED",
                seats_left=8,
            ),
            DepartureOut(
                start_date=date(2026, 12, 1),
                end_date=date(2026, 12, 9),
                price_eur=1650,
                sales_status="ALMOST_FULL",
                seats_left=3,
            ),
        ],
    )


class StubClient:
    """Stands in for the backend client; records every state it is asked to search."""

    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []
        self.fail = False
        self.results = [trip()]
        self.total = 12
        self.alternatives: list[AlternativeOut] = []
        self.no_results: NoResultsOut | None = None
        self.suggestions: list[str] = []

    def search(self, state: dict[str, Any]) -> SearchOut:
        if self.fail:
            raise ApiError("backend down")
        self.calls.append(state)
        return SearchOut(
            state=state,
            results=self.results,
            total_trips=self.total,
            alternatives=self.alternatives,
            no_results=self.no_results,
            suggestions=self.suggestions,
        )


@pytest.fixture
def stub() -> StubClient:
    return StubClient()


@pytest.fixture
def app(stub: StubClient) -> AppTest:
    at = AppTest.from_file(APP, default_timeout=10)
    at.session_state["client"] = stub
    at.run()
    return at


def test_first_load_sends_the_page_state_once(app: AppTest, stub: StubClient) -> None:
    assert not app.exception
    assert len(stub.calls) == 1
    assert stub.calls[0]["text"] is None
    assert stub.calls[0]["date_from"] is None
    assert stub.calls[0]["date_to"] is None


def test_results_are_a_plain_list_with_the_total(app: AppTest) -> None:
    shown = " ".join(m.value for m in app.markdown)

    assert "Japan Classic" in shown
    assert "Japan" in shown
    assert "showing 1 of 12 trips" in shown


def test_reruns_alone_never_call_the_backend(app: AppTest, stub: StubClient) -> None:
    app.run()
    app.run()

    assert len(stub.calls) == 1


def test_a_filter_edit_calls_search_once(app: AppTest, stub: StubClient) -> None:
    app.text_input(key="text").set_value("beach").run()

    assert len(stub.calls) == 2
    assert stub.calls[1]["text"] == "beach"
    app.run()
    assert len(stub.calls) == 2


def test_date_picker_searches_by_start_date_and_says_so(
    app: AppTest, stub: StubClient
) -> None:
    app.date_input(key="dates").set_value((date(2026, 11, 1), date(2026, 11, 30))).run()

    assert len(stub.calls) == 2
    assert stub.calls[1]["date_from"] == "2026-11-01"
    assert stub.calls[1]["date_to"] == "2026-11-30"
    assert stub.calls[1]["date_mode"] == "start"
    assert any("start date" in c.value for c in app.caption)


def test_clearing_the_date_picker_clears_both_dates(
    app: AppTest, stub: StubClient
) -> None:
    app.date_input(key="dates").set_value((date(2026, 11, 1), date(2026, 11, 30))).run()
    app.date_input(key="dates").set_value(()).run()

    assert stub.calls[-1]["date_from"] is None
    assert stub.calls[-1]["date_to"] is None


def test_backend_failure_shows_an_error_and_keeps_the_state(
    app: AppTest, stub: StubClient
) -> None:
    before = dict(app.session_state["state"])
    stub.fail = True

    app.text_input(key="text").set_value("beach").run()

    assert app.error
    assert app.session_state["state"] == before
    assert any("Japan Classic" in m.value for m in app.markdown)


def test_card_shows_trip_facts_and_lowest_returned_price(app: AppTest) -> None:
    shown = " ".join(m.value for m in app.markdown)

    assert "9 days" in shown
    assert "4.8" in shown
    assert "from €1650" in shown


def test_departures_are_nested_with_dates_price_and_seats(app: AppTest) -> None:
    shown = " ".join(m.value for m in app.markdown)

    assert "2026-11-03" in shown
    assert "2026-11-11" in shown
    assert "€1900" in shown
    assert "8 seats left" in shown


def test_only_almost_full_departures_get_the_hurry_label(app: AppTest) -> None:
    shown = " ".join(m.value for m in app.markdown)

    assert shown.count("only 3 seats left") == 1
    assert "only 8 seats left" not in shown


def test_at_most_ten_trips_are_shown_with_the_total(
    app: AppTest, stub: StubClient
) -> None:
    stub.results = [trip(f"Trip {i}") for i in range(10)]
    stub.total = 25

    app.text_input(key="text").set_value("x").run()

    shown = " ".join(m.value for m in app.markdown)
    assert "showing 10 of 25 trips" in shown


def test_zero_results_show_the_no_match_prompt_and_its_button(
    app: AppTest, stub: StubClient
) -> None:
    stub.results = []
    stub.total = 0
    stub.no_results = NoResultsOut(suggest_remove=["dates"])

    app.text_input(key="text").set_value("nothing").run()

    assert any("No exact match — ask the assistant" in m.value for m in app.markdown)
    app.button(key="no_match").click().run()
    assert app.session_state["pending_message"]


def test_alternatives_show_their_label_and_real_trips(
    app: AppTest, stub: StubClient
) -> None:
    stub.results = []
    stub.total = 0
    stub.alternatives = [
        AlternativeOut(label="Keep budget, change dates", results=[trip("Peru Trek")])
    ]
    stub.no_results = NoResultsOut(suggest_remove=["dates"])

    app.text_input(key="text").set_value("nothing").run()

    shown = " ".join(m.value for m in app.markdown)
    assert "Keep budget, change dates" in shown
    assert "Peru Trek" in shown
    assert "from €1650" in shown
    assert "Try removing" not in shown


def test_without_alternatives_the_removable_filters_are_named(
    app: AppTest, stub: StubClient
) -> None:
    stub.results = []
    stub.total = 0
    stub.no_results = NoResultsOut(suggest_remove=["dates", "travel_types"])

    app.text_input(key="text").set_value("nothing").run()

    shown = " ".join(m.value for m in app.markdown)
    assert "Try removing: dates, travel types" in shown


def test_a_suggestion_button_sends_its_text(app: AppTest, stub: StubClient) -> None:
    stub.results = []
    stub.total = 0
    stub.suggestions = ["Remove dates"]
    stub.no_results = NoResultsOut(suggest_remove=["dates"])

    app.text_input(key="text").set_value("nothing").run()
    app.button(key="suggestion_0").click().run()

    assert app.session_state["pending_message"] == "Remove dates"
