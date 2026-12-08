from datetime import date
from typing import Any

import pytest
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


def dep(
    start: date, end: date, price: int, status: str = "CONFIRMED", seats: int = 8
) -> DepartureOut:
    return DepartureOut(
        start_date=start,
        end_date=end,
        price_eur=price,
        sales_status=status,
        seats_left=seats,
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


def refine(app: AppTest) -> None:
    app.button(key="refine").click().run()


def send(app: AppTest, message: str) -> None:
    refine(app)
    app.text_input(key="message").set_value(message).run()


def filtered_search(app: AppTest) -> None:
    """Search by a filter alone: the no-LLM `/search` path."""
    app.number_input(key="max_price").set_value(900)
    app.button(key="search").click().run()


def shown(app: AppTest) -> str:
    return " ".join(m.value for m in app.markdown)


def badges(app: AppTest) -> list[str]:
    return [m.value for m in app.markdown if "badge" in m.value]


def no_match(stub: StubClient) -> None:
    stub.results = []
    stub.total = 0
    stub.no_results = NoResultsOut(suggest_remove=["dates"])


def test_one_column_layout_has_the_bar_dates_filters_and_a_primary_search(
    app: AppTest,
) -> None:
    assert not app.exception
    assert len(app.sidebar) == 0
    assert app.text_input(key="text").value == ""
    assert app.button(key="search").label == "Search"
    assert app.date_input(key="dates").value == ()
    assert app.number_input(key="max_price").value == 0
    assert app.number_input(key="max_days").value == 0
    assert app.multiselect(key="continents").value == []
    assert app.multiselect(key="continents").options == [
        "Africa",
        "America",
        "Asia",
        "Europe",
        "Oceania",
    ]
    assert not app.checkbox
    assert app.button(key="search").proto.type == "primary"
    assert "Japan Classic" in shown(app)


def test_first_load_sends_the_page_state_once_and_dates_are_optional(
    app: AppTest, stub: StubClient
) -> None:
    assert len(stub.calls) == 1
    assert stub.calls[0]["text"] is None
    assert stub.calls[0]["date_from"] is None
    assert stub.calls[0]["date_to"] is None
    assert not app.caption
    assert not stub.chat_calls


def test_reruns_and_filter_edits_alone_never_call_the_backend(
    app: AppTest, stub: StubClient
) -> None:
    app.run()
    app.number_input(key="max_price").set_value(900).run()
    app.number_input(key="max_days").set_value(5).run()
    app.multiselect(key="continents").set_value(["Asia"]).run()
    app.date_input(key="dates").set_value((date(2026, 11, 1), date(2026, 11, 30))).run()

    assert len(stub.calls) == 1
    assert not stub.chat_calls


def test_search_button_sends_dates_and_filters_without_the_llm(
    app: AppTest, stub: StubClient
) -> None:
    app.number_input(key="max_price").set_value(900)
    app.number_input(key="max_days").set_value(7)
    app.multiselect(key="continents").set_value(["Asia", "Europe"])
    app.date_input(key="dates").set_value((date(2026, 11, 1), date(2026, 11, 30)))
    app.button(key="search").click().run()

    assert len(stub.calls) == 2
    sent = stub.calls[1]
    assert sent["text"] is None
    assert sent["max_price"] == 900
    assert sent["max_days"] == 7
    assert sent["continents"] == ["Asia", "Europe"]
    assert "confirmed_only" not in sent
    assert sent["date_from"] == "2026-11-01"
    assert sent["date_to"] == "2026-11-30"
    assert not stub.chat_calls


def test_a_new_query_in_the_bar_goes_to_the_llm_once(
    app: AppTest, stub: StubClient
) -> None:
    stub.reply_state = {
        "text": "cooking",
        "destinations": ["Italy"],
        "date_from": "2026-10-19",
        "date_to": "2026-10-24",
        "date_mode": "fit",
    }
    app.number_input(key="max_price").set_value(900)

    app.text_input(key="text").set_value("a cooking trip in Italy 19-24 october").run()

    assert len(stub.chat_calls) == 1 and len(stub.calls) == 1
    state, history, message = stub.chat_calls[0]
    assert message == "a cooking trip in Italy 19-24 october"
    assert state["text"] is None and state["max_price"] == 900
    assert history == []
    assert app.text_input(key="text").value == "cooking"
    assert app.date_input(key="dates").value == (date(2026, 10, 19), date(2026, 10, 24))
    assert app.session_state["mode"] == "normal"
    app.run()
    assert len(stub.chat_calls) == 1


def test_search_with_the_stored_text_does_not_call_the_llm(
    app: AppTest, stub: StubClient
) -> None:
    stub.reply_state = {"text": "cooking", "date_mode": "fit"}
    app.text_input(key="text").set_value("a cooking trip").run()
    app.number_input(key="max_price").set_value(900)

    app.button(key="search").click().run()

    assert len(stub.chat_calls) == 1
    assert stub.calls[-1]["text"] == "cooking" and stub.calls[-1]["max_price"] == 900


def test_the_llm_search_shows_a_status_that_ends_complete(
    app: AppTest, stub: StubClient
) -> None:
    app.text_input(key="text").set_value("beach").run()

    assert [s.label for s in app.status] == ["Search complete"]
    assert app.status[0].state == "complete"


def test_a_failed_llm_search_shows_the_status_as_error(
    app: AppTest, stub: StubClient
) -> None:
    stub.fail = True
    app.text_input(key="text").set_value("beach").run()

    assert app.status[0].state == "error"
    assert [e.value for e in app.error] == ["backend down"]


def test_search_replaces_the_stored_continents_and_clearing_removes_them(
    app: AppTest, stub: StubClient
) -> None:
    stub.reply_state = {"text": None, "continents": ["Asia"], "date_mode": "fit"}
    send(app, "Asia")
    assert app.multiselect(key="continents").value == ["Asia"]

    app.multiselect(key="continents").set_value(["Europe"])
    app.button(key="search").click().run()
    assert stub.calls[-1]["continents"] == ["Europe"]

    app.multiselect(key="continents").set_value([])
    app.button(key="search").click().run()
    assert stub.calls[-1]["continents"] == []


def test_search_keeps_a_confirmed_only_the_assistant_set(
    app: AppTest, stub: StubClient
) -> None:
    stub.reply_state = {"text": None, "confirmed_only": True, "date_mode": "fit"}
    send(app, "only confirmed")

    app.button(key="search").click().run()

    assert stub.calls[-1]["confirmed_only"] is True


def test_a_filter_cleared_and_added_again_applies_on_search(
    app: AppTest, stub: StubClient
) -> None:
    app.number_input(key="max_price").set_value(900).run()
    app.button(key="search").click().run()
    app.number_input(key="max_price").set_value(0).run()
    app.number_input(key="max_price").set_value(900).run()
    app.button(key="search").click().run()

    assert stub.calls[-1]["max_price"] == 900
    app.number_input(key="max_price").set_value(0).run()
    app.button(key="search").click().run()
    assert stub.calls[-1]["max_price"] is None


def test_changed_dates_search_by_start_and_the_note_says_so(
    app: AppTest, stub: StubClient
) -> None:
    app.date_input(key="dates").set_value((date(2026, 11, 1), date(2026, 11, 30))).run()
    app.button(key="search").click().run()

    assert stub.calls[1]["date_mode"] == "start"
    assert [c.value for c in app.caption] == ["Trips depart inside the date range."]


def test_the_note_says_whole_trip_when_the_stored_mode_is_fit(
    app: AppTest, stub: StubClient
) -> None:
    stub.reply_state = {
        "text": None,
        "date_from": "2026-10-19",
        "date_to": "2026-10-24",
        "date_mode": "fit",
    }
    send(app, "19-24 October")

    assert any("whole trip must fit" in c.value for c in app.caption)
    app.button(key="search").click().run()
    assert stub.calls[-1]["date_mode"] == "fit"
    assert stub.calls[-1]["date_to"] == "2026-10-24"
    assert any("whole trip must fit" in c.value for c in app.caption)


def test_clearing_both_dates_resets_the_mode_and_hides_the_note(
    app: AppTest, stub: StubClient
) -> None:
    app.date_input(key="dates").set_value((date(2026, 11, 1), date(2026, 11, 30))).run()
    app.button(key="search").click().run()
    app.date_input(key="dates").set_value(()).run()
    app.button(key="search").click().run()

    assert stub.calls[-1]["date_from"] is None
    assert stub.calls[-1]["date_to"] is None
    assert stub.calls[-1]["date_mode"] == "fit"
    assert not app.caption


def test_a_one_date_partial_selection_keeps_the_stored_dates(
    app: AppTest, stub: StubClient
) -> None:
    stub.reply_state = {"text": None, "date_to": "2026-10-24", "date_mode": "fit"}
    send(app, "until 24 October")
    app.date_input(key="dates").set_value((date(2026, 11, 1),))

    app.button(key="search").click().run()

    assert stub.calls[-1]["date_to"] == "2026-10-24"
    assert stub.calls[-1]["date_from"] is None
    assert stub.calls[-1]["date_mode"] == "fit"


def test_search_keeps_the_fields_that_have_no_widget(
    app: AppTest, stub: StubClient
) -> None:
    stub.reply_state = {
        "text": None,
        "travel_types": ["cooking"],
        "max_physical": "LOW",
        "date_mode": "fit",
    }
    send(app, "cooking, easy")

    app.button(key="search").click().run()

    assert stub.calls[-1]["travel_types"] == ["cooking"]
    assert stub.calls[-1]["max_physical"] == "LOW"


def test_a_failed_search_shows_an_error_and_keeps_state_and_results(
    app: AppTest, stub: StubClient
) -> None:
    before = dict(app.session_state["state"])
    stub.fail = True

    app.text_input(key="text").set_value("beach").run()

    assert app.error
    assert app.session_state["state"] == before
    assert "Japan Classic" in shown(app)


def test_results_are_two_tabs_trips_and_departures(app: AppTest) -> None:
    assert [t.label for t in app.tabs] == ["Trips", "Departures"]


def test_trips_tab_card_shows_facts_and_a_departure_count_not_the_departures(
    app: AppTest,
) -> None:
    trips_tab = app.tabs[0]
    text = " ".join(m.value for m in trips_tab.markdown)

    assert "12 trips found" in text
    assert "Japan Classic" in text
    assert "9 days" in text
    assert "4.8" in text
    assert "From €1650" in text
    assert "2 departures" in text
    assert "2026-11-03" not in text


def test_trips_are_three_per_row(app: AppTest, stub: StubClient) -> None:
    stub.results = [trip(f"Trip {i}") for i in range(4)]

    app.text_input(key="text").set_value("x").run()

    assert (
        sorted(len(c.children) for c in app.columns if len(c.children) == 1) == [1] * 6
    )
    assert "Trip 3" in " ".join(m.value for m in app.tabs[0].markdown)


def test_departures_tab_lists_departures_by_start_date_under_month_headings(
    app: AppTest, stub: StubClient
) -> None:
    stub.results = [
        trip("Late Trip", [dep(date(2026, 12, 25), date(2026, 12, 30), 900)]),
        trip("Early Trip", [dep(date(2026, 11, 3), date(2026, 11, 11), 1900)]),
        trip(
            "Mid Trip",
            [dep(date(2026, 12, 1), date(2026, 12, 9), 1650, "ALMOST_FULL", 3)],
        ),
    ]

    app.text_input(key="text").set_value("x").run()

    tab = app.tabs[1]
    text = " ".join(m.value for m in tab.markdown)
    assert "3 departures found" in text
    order = [
        text.index(x)
        for x in (
            "November 2026",
            "Early Trip",
            "December 2026",
            "Mid Trip",
            "Late Trip",
        )
    ]
    assert order == sorted(order)
    assert "25 DEC" in text
    assert "2026-12-25 → 2026-12-30 (6 days)" in text
    assert "€1650" in text
    assert text.count("only 3 seats left") == 1
    assert "only 8 seats left" not in text


def test_departures_tab_follows_a_price_sort_with_no_month_headings(
    app: AppTest, stub: StubClient
) -> None:
    stub.results = [
        trip("Dear Trip", [dep(date(2026, 11, 3), date(2026, 11, 11), 1900)]),
        trip("Cheap Trip", [dep(date(2026, 12, 25), date(2026, 12, 30), 900)]),
        trip("Mid Trip", [dep(date(2026, 12, 1), date(2026, 12, 9), 1650)]),
    ]
    stub.reply_state = {"text": "x", "sort": "price", "date_mode": "fit"}
    send(app, "cheapest")

    text = " ".join(m.value for m in app.tabs[1].markdown)
    order = [text.index(x) for x in ("Cheap Trip", "Mid Trip", "Dear Trip")]
    assert order == sorted(order)
    assert "###" not in text
    assert "2026-12-25 → 2026-12-30 (6 days)" in text


def test_departures_tab_keeps_date_order_for_other_sorts(
    app: AppTest, stub: StubClient
) -> None:
    stub.results = [
        trip("Late Trip", [dep(date(2026, 12, 25), date(2026, 12, 30), 900)]),
        trip("Early Trip", [dep(date(2026, 11, 3), date(2026, 11, 11), 1900)]),
    ]
    stub.reply_state = {"text": "x", "sort": "rating", "date_mode": "fit"}
    send(app, "best rated")

    text = " ".join(m.value for m in app.tabs[1].markdown)
    assert (
        text.index("November 2026") < text.index("Early Trip") < text.index("Late Trip")
    )


def test_at_most_ten_trips_are_shown_with_the_total(
    app: AppTest, stub: StubClient
) -> None:
    stub.results = [trip(f"Trip {i}") for i in range(10)]
    stub.total = 25

    app.text_input(key="text").set_value("x").run()

    assert "showing 10 of 25 trips" in shown(app)
    assert "25 trips found" in shown(app)


def test_zero_results_say_so_and_offer_refine_with_ai(
    app: AppTest, stub: StubClient
) -> None:
    no_match(stub)
    stub.alternatives = [
        AlternativeOut(label="Keep budget, change dates", results=[trip("Peru Trek")])
    ]
    stub.suggestions = ["Keep budget, change dates", "Remove dates"]

    filtered_search(app)

    text = shown(app)
    assert "No exact match" in text
    assert app.button(key="refine").label == "Refine with AI"
    assert [b.label for b in app.button if b.key.startswith("suggestion")] == [
        "Remove dates"
    ]
    assert not stub.chat_calls


def test_zero_results_show_each_alternative_label_once(
    app: AppTest, stub: StubClient
) -> None:
    no_match(stub)
    stub.alternatives = [
        AlternativeOut(label="Keep Japan, change dates", results=[trip("Tokyo")]),
        AlternativeOut(label="Keep dates, change text", results=[trip("Peru")]),
    ]
    stub.suggestions = [
        "Keep Japan, change dates",
        "Keep dates, change text",
        "Try removing dates",
    ]

    filtered_search(app)

    labels = [b.label.replace(":blue[", "").rstrip("]") for b in app.button]
    assert labels.count("Keep Japan, change dates") == 1
    assert labels.count("Keep dates, change text") == 1
    assert [b.label for b in app.button if b.key.startswith("suggestion")] == [
        "Try removing dates"
    ]


def two_alternatives(stub: StubClient) -> None:
    no_match(stub)
    stub.alternatives = [
        AlternativeOut(
            label="Keep Japan, change dates", results=[trip("Tokyo Lights")]
        ),
        AlternativeOut(label="Keep dates, change budget", results=[trip("Peru Trek")]),
    ]


def test_alternatives_are_blue_buttons_with_nothing_selected_and_a_hint(
    app: AppTest, stub: StubClient
) -> None:
    two_alternatives(stub)

    filtered_search(app)

    assert [b.label for b in app.button if b.key.startswith("alternative")] == [
        ":blue[Keep Japan, change dates]",
        ":blue[Keep dates, change budget]",
    ]
    text = shown(app)
    assert "Pick an option to see its trips" in text
    assert "Tokyo Lights" not in text and "Peru Trek" not in text


def test_clicking_an_alternative_shows_only_its_trips_and_switches_without_calls(
    app: AppTest, stub: StubClient
) -> None:
    two_alternatives(stub)
    filtered_search(app)
    calls, state = len(stub.calls), app.session_state["state"]

    app.button(key="alternative_0").click().run()

    text = shown(app)
    assert "Tokyo Lights" in text and "from €1650" in text
    assert "Peru Trek" not in text
    assert "Keep Japan, change dates" in app.button(key="alternative_0").label
    assert app.button(key="alternative_0").label.startswith("● ")
    assert not app.button(key="alternative_1").label.startswith("● ")
    app.button(key="alternative_1").click().run()
    assert "Peru Trek" in shown(app) and "Tokyo Lights" not in shown(app)
    assert len(stub.calls) == calls and not stub.chat_calls
    assert app.session_state["state"] == state
    assert app.session_state["mode"] == "normal"


def test_a_new_search_resets_the_selected_alternative(
    app: AppTest, stub: StubClient
) -> None:
    two_alternatives(stub)
    filtered_search(app)
    app.button(key="alternative_0").click().run()

    app.button(key="search").click().run()

    assert "Tokyo Lights" not in shown(app)
    assert "Pick an option to see its trips" in shown(app)


def test_without_suggestions_the_removable_filters_are_named(
    app: AppTest, stub: StubClient
) -> None:
    no_match(stub)
    stub.no_results = NoResultsOut(suggest_remove=["dates", "travel_types"])

    filtered_search(app)

    assert "Try removing: dates, travel types" in shown(app)


def test_a_suggestion_sends_a_chat_message_in_assistant_mode(
    app: AppTest, stub: StubClient
) -> None:
    no_match(stub)
    stub.suggestions = ["Remove dates"]
    filtered_search(app)
    stub.reply_state = {"text": None, "date_mode": "fit"}

    app.button(key="suggestion_0").click().run()

    assert stub.chat_calls[0][2] == "Remove dates"
    assert app.text_input(key="message").placeholder.startswith("Tell me more")


def test_refine_with_ai_with_results_switches_the_bar_without_a_call(
    app: AppTest, stub: StubClient
) -> None:
    assert "No exact match" not in shown(app)
    assert not app.text_input(key="text").placeholder.startswith("Tell me more")

    refine(app)

    assert app.text_input(key="message").placeholder == (
        "Tell me more: dates, budget, interests…"
    )
    assert len(stub.calls) == 1
    assert not stub.chat_calls


def test_refine_with_ai_from_zero_results_calls_nothing(
    app: AppTest, stub: StubClient
) -> None:
    no_match(stub)
    filtered_search(app)

    refine(app)

    assert not stub.chat_calls
    assert len(stub.calls) == 2
    assert app.text_input(key="message")


def test_assistant_mode_shows_the_search_text_caption(
    app: AppTest, stub: StubClient
) -> None:
    stub.reply_state = {"text": "beach", "date_mode": "fit"}
    app.text_input(key="text").set_value("beach").run()

    refine(app)

    assert "Searching: beach" in [c.value for c in app.caption]


def test_the_first_message_sends_the_current_search_as_state(
    app: AppTest, stub: StubClient
) -> None:
    stub.reply_state = {"text": "beach", "max_price": 900, "date_mode": "fit"}
    app.text_input(key="text").set_value("beach")
    app.number_input(key="max_price").set_value(900)
    app.button(key="search").click().run()

    send(app, "something relaxing")

    state, history, message = stub.chat_calls[1]
    assert message == "something relaxing"
    assert [h["text"] for h in history][0] == "beach"
    assert state["text"] == "beach"
    assert state["max_price"] == 900


def test_a_reply_refreshes_caption_filters_dates_bar_and_results(
    app: AppTest, stub: StubClient
) -> None:
    stub.reply_state = {
        "text": "beach",
        "date_from": "2026-10-19",
        "date_to": "2026-10-24",
        "date_mode": "fit",
        "max_price": 1500,
        "max_days": 8,
        "continents": ["Europe"],
    }
    stub.results = [trip("Beach Escape")]

    send(app, "beach in october under 1500")

    assert app.number_input(key="max_price").value == 1500
    assert app.number_input(key="max_days").value == 8
    assert app.multiselect(key="continents").value == ["Europe"]
    assert app.date_input(key="dates").value == (date(2026, 10, 19), date(2026, 10, 24))
    assert "Searching: beach" in [c.value for c in app.caption]
    assert app.text_input(key="message").value == ""
    assert "Beach Escape" in shown(app)
    assert len(stub.calls) == 1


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
    app.text_input(key="message").set_value("I only have 19-24 October").run()

    sent_state, history, _ = stub.chat_calls[1]
    assert sent_state["travel_types"] == ["cooking"]
    assert [h["role"] for h in history] == ["user", "assistant"]
    assert app.date_input(key="dates").value == (date(2026, 10, 19), date(2026, 10, 24))


def test_history_sits_in_an_expander_open_in_assistant_mode_and_gone_after_back(
    app: AppTest, stub: StubClient
) -> None:
    assert not app.expander
    stub.reply_state = {"text": None, "date_mode": "fit"}
    send(app, "hello")

    assert app.expander[0].label == "Conversation (2 messages)"
    assert app.expander[0].proto.expanded is True
    assert [m.markdown[0].value for m in app.chat_message] == ["hello", "Sure."]

    app.button(key="back").click().run()

    assert not app.expander


def test_history_survives_search_but_back_clears_it_with_badges_and_degraded(
    app: AppTest, stub: StubClient
) -> None:
    stub.reply_state = {"text": "beach", "date_mode": "fit"}
    send(app, "beach please")
    app.button(key="search").click().run()
    assert app.expander[0].label == "Conversation (2 messages)"
    app.session_state["degraded"] = True

    app.button(key="back").click().run()

    assert not app.expander
    assert not badges(app)
    assert app.session_state["degraded"] is False
    assert app.text_input(key="text").value == "beach"
    refine(app)
    stub.reply_state = {"text": "beach", "date_mode": "fit"}
    app.text_input(key="message").set_value("and?").run()

    assert app.expander[0].label == "Conversation (2 messages)"
    assert stub.chat_calls[1][1] == []


def test_search_in_assistant_mode_is_deterministic_and_keeps_the_mode(
    app: AppTest, stub: StubClient
) -> None:
    stub.reply_state = {"text": "beach", "date_mode": "fit"}
    send(app, "beach")
    app.number_input(key="max_price").set_value(900)

    app.button(key="search").click().run()

    assert len(stub.chat_calls) == 1
    assert stub.calls[-1]["max_price"] == 900
    assert stub.calls[-1]["text"] == "beach"
    assert app.text_input(key="message").placeholder.startswith("Tell me more")


def test_back_to_normal_search_keeps_state_and_restores_the_bar_text(
    app: AppTest, stub: StubClient
) -> None:
    stub.reply_state = {"text": "beach", "max_price": 900, "date_mode": "fit"}
    send(app, "beach under 900")
    calls = len(stub.calls)

    app.button(key="back").click().run()

    assert app.text_input(key="text").value == "beach"
    assert app.number_input(key="max_price").value == 900
    assert len(stub.calls) == calls
    assert len(stub.chat_calls) == 1
    assert not [c for c in app.caption if c.value.startswith("Searching")]


def test_change_badges_are_readable_and_never_show_text_synonyms(
    app: AppTest, stub: StubClient
) -> None:
    stub.reply_state = {
        "text": "beach",
        "text_synonyms": ["sea", "coast"],
        "max_physical": "LOW",
        "moods": {"relax": 2},
        "travel_types": ["cooking"],
        "max_price": 1500,
        "date_mode": "start",
    }

    send(app, "easy, relaxing, cooking, under 1500")

    found = " ".join(badges(app))
    for label in ("beach", "Low effort", "Relax", "cooking", "Max €1500"):
        assert f":blue-badge[{label}]" in found
    assert "sea" not in found
    assert "coast" not in found
    assert "max_physical" not in found
    assert found.count("badge") == 5


def test_the_continents_badge_is_readable(app: AppTest, stub: StubClient) -> None:
    stub.reply_state = {
        "text": None,
        "continents": ["Asia", "Europe"],
        "date_mode": "fit",
    }

    send(app, "Asia or Europe")

    assert badges(app) == [":blue-badge[Asia, Europe]"]


def test_badges_show_only_the_latest_change(app: AppTest, stub: StubClient) -> None:
    stub.reply_state = {"text": None, "max_price": 900, "date_mode": "fit"}
    send(app, "cheaper")
    assert badges(app) == [":blue-badge[Max €900]"]

    app.text_input(key="message").set_value("thanks").run()

    assert not badges(app)


def test_a_degraded_reply_is_a_warning_and_results_stay(
    app: AppTest, stub: StubClient
) -> None:
    stub.reply_state = {"text": None, "date_mode": "fit"}
    stub.reply_message = "Here's what matches your current search; could you rephrase?"
    stub.degraded = True

    send(app, "hmm")

    assert [w.value for w in app.warning] == [stub.reply_message]
    assert "Japan Classic" in shown(app)


def test_a_manual_search_clears_the_degraded_warning(
    app: AppTest, stub: StubClient
) -> None:
    stub.reply_state = {"text": None, "date_mode": "fit"}
    stub.degraded = True
    send(app, "hmm")
    assert app.warning

    app.button(key="search").click().run()

    assert not app.warning


def test_faq_links_in_a_reply_stay_clickable_markdown(
    app: AppTest, stub: StubClient
) -> None:
    stub.reply_state = {"text": None, "date_mode": "fit"}
    stub.reply_message = "See [the FAQ](https://example.com/faq)."

    send(app, "refunds?")

    assert app.chat_message[1].markdown[0].value == stub.reply_message


def test_a_chat_failure_shows_an_error_and_keeps_state_history_and_badges(
    app: AppTest, stub: StubClient
) -> None:
    stub.reply_state = {"text": None, "max_price": 900, "date_mode": "fit"}
    send(app, "cheaper")
    state = dict(app.session_state["state"])
    stub.fail = True

    app.text_input(key="message").set_value("again").run()

    assert app.error
    assert app.session_state["state"] == state
    assert app.expander[0].label == "Conversation (2 messages)"
    assert badges(app)
