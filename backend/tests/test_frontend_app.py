from datetime import date
from typing import Any

import pytest
from components import NO_MATCH_MESSAGE
from streamlit.testing.v1 import AppTest

from api_client import (
    AlternativeOut,
    ApiError,
    ChatOut,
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
        self.chat_calls: list[tuple[dict[str, Any], list[dict[str, str]], str]] = []
        self.reply_state: dict[str, Any] = {}
        self.reply_message = "Sure."
        self.degraded = False

    def chat(
        self, state: dict[str, Any], history: list[dict[str, str]], message: str
    ) -> ChatOut:
        if self.fail:
            raise ApiError("backend down")
        self.chat_calls.append((state, history, message))
        return ChatOut(
            state=self.reply_state,
            results=self.results,
            total_trips=self.total,
            alternatives=self.alternatives,
            no_results=self.no_results,
            suggestions=self.suggestions,
            message=self.reply_message,
            degraded=self.degraded,
        )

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
    assert "(only" not in shown


def test_only_almost_full_departures_get_the_hurry_label(app: AppTest) -> None:
    shown = " ".join(m.value for m in app.markdown)

    assert shown.count("only 3 seats left") == 1
    assert "3 seats left (only" not in shown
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
    assert stub.chat_calls[0][2] == NO_MATCH_MESSAGE


def test_alternatives_show_their_label_and_real_trips(
    app: AppTest, stub: StubClient
) -> None:
    stub.results = []
    stub.total = 0
    stub.alternatives = [
        AlternativeOut(label="Keep budget, change dates", results=[trip("Peru Trek")])
    ]
    stub.suggestions = ["Keep budget, change dates", "Remove dates"]
    stub.no_results = NoResultsOut(suggest_remove=["dates"])

    app.text_input(key="text").set_value("nothing").run()

    shown = " ".join(m.value for m in app.markdown)
    labels = [m.value.lstrip("# ") for m in app.markdown] + [
        b.label for b in app.button
    ]
    assert labels.count("Keep budget, change dates") == 1
    assert "Peru Trek" in shown
    assert "from €1650" in shown
    assert "Try removing" not in shown


def test_without_alternatives_the_removable_filters_are_named(
    app: AppTest, stub: StubClient
) -> None:
    stub.results = []
    stub.total = 0
    stub.suggestions = ["Remove dates", "Remove travel types"]
    stub.no_results = NoResultsOut(suggest_remove=["dates", "travel_types"])

    app.text_input(key="text").set_value("nothing").run()

    shown = " ".join(m.value for m in app.markdown)
    assert [b.label for b in app.button if b.key.startswith("suggestion")] == [
        "Remove dates",
        "Remove travel types",
    ]
    assert "Try removing" not in shown


def test_a_suggestion_button_sends_its_text(app: AppTest, stub: StubClient) -> None:
    stub.results = []
    stub.total = 0
    stub.suggestions = ["Remove dates"]
    stub.no_results = NoResultsOut(suggest_remove=["dates"])

    app.text_input(key="text").set_value("nothing").run()
    app.button(key="suggestion_0").click().run()

    assert stub.chat_calls[0][2] == "Remove dates"


def send(app: AppTest, message: str) -> None:
    app.chat_input[0].set_value(message).run()


def test_a_message_calls_chat_and_the_reply_state_replaces_the_page(
    app: AppTest, stub: StubClient
) -> None:
    stub.reply_state = {
        "text": "beach",
        "date_from": "2026-10-19",
        "date_to": "2026-10-24",
        "date_mode": "fit",
        "max_price": 1500,
        "confirmed_only": True,
    }

    send(app, "beach in october under 1500")

    state, history, message = stub.chat_calls[0]
    assert message == "beach in october under 1500"
    assert history == []
    assert state["text"] is None
    assert app.session_state["state"] == stub.reply_state
    assert app.text_input(key="text").value == "beach"
    assert app.number_input(key="max_price").value == 1500
    assert app.checkbox(key="confirmed_only").value is True
    assert app.date_input(key="dates").value == (date(2026, 10, 19), date(2026, 10, 24))
    assert any("whole trip" in c.value for c in app.caption)
    assert len(stub.calls) == 1
    assert [m.markdown[0].value for m in app.chat_message] == [
        "beach in october under 1500",
        "Sure.",
    ]


def test_cooking_class_then_dates_leaves_both_applied(
    app: AppTest, stub: StubClient
) -> None:
    stub.reply_state = {"text": None, "travel_types": ["cooking"], "date_mode": "fit"}
    send(app, "only trips with a cooking class")
    stub.reply_state = {
        "text": None,
        "travel_types": ["cooking"],
        "date_from": "2026-10-19",
        "date_to": "2026-10-24",
        "date_mode": "fit",
    }

    send(app, "I only have 19-24 October")

    sent_state, history, _ = stub.chat_calls[1]
    assert sent_state["travel_types"] == ["cooking"]
    assert [h["role"] for h in history] == ["user", "assistant"]
    shown = app.session_state["state"]
    assert shown["travel_types"] == ["cooking"]
    assert shown["date_from"] == "2026-10-19"
    assert shown["date_mode"] == "fit"
    assert app.date_input(key="dates").value == (date(2026, 10, 19), date(2026, 10, 24))
    assert any("whole trip" in c.value for c in app.caption)


def test_a_filter_edit_mid_chat_keeps_history_and_reaches_the_next_chat(
    app: AppTest, stub: StubClient
) -> None:
    stub.reply_state = {"text": None, "travel_types": ["cooking"], "date_mode": "fit"}
    send(app, "cooking please")

    app.number_input(key="max_price").set_value(900).run()
    send(app, "and?")

    assert [m.markdown[0].value for m in app.chat_message][:2] == [
        "cooking please",
        "Sure.",
    ]
    sent_state, history, _ = stub.chat_calls[1]
    assert sent_state["max_price"] == 900
    assert sent_state["travel_types"] == ["cooking"]
    assert len(history) == 2


def test_change_badges_name_the_changed_fields_and_clear_on_the_next_message(
    app: AppTest, stub: StubClient
) -> None:
    stub.reply_state = {"text": None, "max_price": 900, "date_mode": "fit"}
    send(app, "cheaper")

    badges = [m.value for m in app.markdown if "badge" in m.value]
    assert badges == [":blue-badge[max price]"]

    stub.reply_state = {"text": None, "max_price": 900, "date_mode": "fit"}
    send(app, "thanks")

    assert not [m for m in app.markdown if "badge" in m.value]


def test_changed_fields_is_pure_and_treats_unset_and_empty_alike() -> None:
    from components import changed_fields

    before = {"text": None, "destinations": [], "max_price": 900}
    after = {"text": "beach", "destinations": None, "max_price": 900, "min_days": 3}

    assert changed_fields(before, after) == ["min_days", "text"]
    assert before["max_price"] == 900


def test_degraded_reply_shows_its_message_and_the_results(
    app: AppTest, stub: StubClient
) -> None:
    stub.reply_state = {"text": None, "date_mode": "fit"}
    stub.reply_message = "Here's what matches your current search; could you rephrase?"
    stub.degraded = True

    send(app, "hmm")

    assert [w.value for w in app.warning] == [stub.reply_message]
    assert any("Japan Classic" in m.value for m in app.markdown)


def test_a_chat_failure_shows_an_error_and_leaves_state_and_history(
    app: AppTest, stub: StubClient
) -> None:
    stub.reply_state = {"text": None, "date_mode": "fit"}
    send(app, "first")
    state = dict(app.session_state["state"])
    stub.fail = True

    send(app, "second")

    assert app.error
    assert app.session_state["state"] == state
    assert len(app.session_state["history"]) == 2


def test_a_filter_edit_keeps_the_fit_mode_of_unchanged_chat_dates(
    app: AppTest, stub: StubClient
) -> None:
    stub.reply_state = {
        "text": None,
        "date_from": "2026-10-19",
        "date_to": "2026-10-24",
        "date_mode": "fit",
    }
    send(app, "19-24 October")

    app.number_input(key="max_price").set_value(900).run()

    assert stub.calls[-1]["date_mode"] == "fit"
    assert stub.calls[-1]["date_to"] == "2026-10-24"


def test_chat_dates_with_only_date_to_survive_a_filter_edit(
    app: AppTest, stub: StubClient
) -> None:
    stub.reply_state = {"text": None, "date_to": "2026-10-24", "date_mode": "fit"}
    send(app, "until 24 October")

    app.number_input(key="max_price").set_value(900).run()

    assert stub.calls[-1]["date_to"] == "2026-10-24"
    assert stub.calls[-1]["date_from"] is None
    assert stub.calls[-1]["date_mode"] == "fit"


def test_a_one_date_partial_selection_does_not_search(
    app: AppTest, stub: StubClient
) -> None:
    app.date_input(key="dates").set_value((date(2026, 11, 1),)).run()

    assert len(stub.calls) == 1
    assert app.session_state["state"].get("date_to") is None


def test_a_failed_search_leaves_state_and_is_retried(
    app: AppTest, stub: StubClient
) -> None:
    before = dict(app.session_state["state"])
    stub.fail = True
    app.text_input(key="text").set_value("beach").run()
    assert app.error
    assert app.session_state["state"] == before

    stub.fail = False
    app.run()

    assert stub.calls[-1]["text"] == "beach"
    assert app.session_state["state"]["text"] == "beach"


def test_a_filter_edit_search_clears_the_badges(app: AppTest, stub: StubClient) -> None:
    stub.reply_state = {"text": None, "max_price": 900, "date_mode": "fit"}
    send(app, "cheaper")
    assert [m for m in app.markdown if "badge" in m.value]

    app.text_input(key="text").set_value("beach").run()

    assert not [m for m in app.markdown if "badge" in m.value]


def test_a_failed_chat_keeps_the_badges(app: AppTest, stub: StubClient) -> None:
    stub.reply_state = {"text": None, "max_price": 900, "date_mode": "fit"}
    send(app, "cheaper")
    stub.fail = True

    send(app, "again")

    assert [m for m in app.markdown if "badge" in m.value]
