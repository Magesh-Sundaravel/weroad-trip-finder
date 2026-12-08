from datetime import date
from typing import Any

import pytest
from streamlit.testing.v1 import AppTest

from api_client import ApiError, SearchOut, TripOut
from config import REPO_ROOT

APP = str(REPO_ROOT / "frontend" / "app.py")


class StubClient:
    """Stands in for the backend client; records every state it is asked to search."""

    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []
        self.fail = False

    def search(self, state: dict[str, Any]) -> SearchOut:
        if self.fail:
            raise ApiError("backend down")
        self.calls.append(state)
        return SearchOut(
            state=state,
            results=[TripOut(title="Japan Classic", destination="Japan")],
            total_trips=12,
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
