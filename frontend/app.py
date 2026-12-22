"""Streamlit search page: a keyword search bar, and the assistant in a sidebar panel (ADR-0024)."""

import uuid
from datetime import date
from typing import Any

import streamlit as st

import components
from api_client import ApiClient, ApiError, SearchOut, Unavailable
from config import get_settings

# the continents the catalog uses (backend/catalog/continents.py); the API has no list endpoint
CONTINENTS = ["Africa", "America", "Asia", "Europe", "Oceania"]

GREETING = (
    "Hi! I'm your trip assistant. Tell me what you have in mind, even if it's "
    "vague, and I'll find trips you can book. I start from the search on this "
    "page, so you don't need to repeat it."
)
EXAMPLES = [
    "I want to go somewhere warm",
    "A trip with a cooking class",
    "I don't know where to go yet",
]

# what the search is about, with no widget: replaced when the bar text changes (ADR-0024)
TOPIC_FIELDS = ("text_synonyms", "destinations", "travel_types", "moods")


def page_fields() -> dict[str, Any]:
    """Read the widgets as the SearchState fields they own (the Page state)."""
    ss = st.session_state
    stored = ss.get("state", {})
    picked: tuple[date, ...] = tuple(ss.get("dates", ()))
    stored_dates = (stored.get("date_from"), stored.get("date_to"))
    dates: tuple[str | None, str | None]
    if len(picked) == 2:
        dates = (picked[0].isoformat(), picked[1].isoformat())
    elif not picked:
        dates = (None, None)
    else:
        # untouched, or a one-date partial selection: keep the stored dates
        dates = stored_dates
    if not any(dates):
        mode = "fit"
    elif dates == stored_dates:
        mode = stored.get("date_mode", "fit")
    else:
        mode = "start"
    date_from, date_to = dates
    return {
        "text": (ss.get("query") or "").strip() or None,
        "date_from": date_from,
        "date_to": date_to,
        "date_mode": mode,
        "max_price": ss.get("max_price") or None,
        "max_days": ss.get("max_days") or None,
        "continents": list(ss.get("continents", [])),
    }


def search(client: ApiClient, state: dict[str, Any]) -> SearchOut | None:
    """Call `/search` with a spinner; show an error and return None on failure."""
    try:
        with st.spinner("Searching..."):
            return client.search(state)
    except ApiError as exc:
        st.error(str(exc))
        return None


def request_search() -> None:
    """Record a click on Search or Enter in the bar."""
    st.session_state.search_requested = True


def send_typed() -> None:
    """Record the message typed in the assistant panel."""
    st.session_state.pending = st.session_state.chat


def send_example(message: str) -> None:
    """Record a click on an example prompt."""
    st.session_state.pending = message


def merged_state() -> dict[str, Any]:
    """Return the stored state with the Page fields on top.

    A changed bar text is a new subject: it also drops the stored `TOPIC_FIELDS`.
    """
    stored = st.session_state.get("state", {})
    fields = page_fields()
    if fields["text"] != stored.get("text"):
        stored = {k: v for k, v in stored.items() if k not in TOPIC_FIELDS}
    return {**stored, **fields}


def show_state(state: dict[str, Any]) -> None:
    """Set the bar, date and filter widgets from `state`; call before they render."""
    st.session_state.query = state.get("text") or ""
    st.session_state.dates = tuple(
        date.fromisoformat(d)
        for d in (state.get("date_from"), state.get("date_to"))
        if d
    )
    st.session_state.max_price = state.get("max_price") or 0
    st.session_state.max_days = state.get("max_days") or 0
    st.session_state.continents = list(state.get("continents") or [])


def chat(client: ApiClient, message: str) -> bool:
    """Send `message` to `/chat` with the stored state and the Page fields; on success replace the state, results and history.

    When the assistant is unavailable, the message is searched as raw keywords
    instead and the history is left alone.

    Args:
        client: The backend client.
        message: The user message.

    Returns:
        True when the backend replied; on failure an error is shown, nothing changes.
    """
    ss = st.session_state
    history = ss.setdefault("history", [])
    before = ss.get("state", {})
    session_id = ss.setdefault("session_id", str(uuid.uuid4()))
    with st.status("Understanding your search...") as status:
        try:
            reply = client.chat(merged_state(), history, message, session_id)
        except ApiError as exc:
            status.update(label="Search failed", state="error")
            st.error(str(exc))
            return False
        status.update(label="Search complete", state="complete")
    if isinstance(reply, Unavailable):
        return basic_search(client, message)
    ss.unavailable = False
    st.session_state.history = history + [
        {"role": "user", "text": message},
        {"role": "assistant", "text": reply.message},
    ]
    st.session_state.degraded = reply.degraded
    st.session_state.badges = components.change_badges(before, reply.state)
    st.session_state.state = reply.state
    st.session_state.response = reply
    st.session_state.pop("alternative", None)
    show_state(reply.state)
    return True


def basic_search(client: ApiClient, message: str) -> bool:
    """Search `message` as raw keywords over the Page state, with no assistant.

    Returns:
        True when the search ran; on failure an error is shown, nothing changes.
    """
    ss = st.session_state
    ss.query = message
    state = {**merged_state(), "text_synonyms": []}
    response = search(client, state)
    if response is None:
        return False
    ss.unavailable = True
    ss.state = response.state
    ss.response = response
    ss.pop("alternative", None)
    ss.badges = []
    ss.degraded = False
    show_state(response.state)
    return True


def run_search(client: ApiClient) -> None:
    """Search the Page state over the stored state; keep everything on failure."""
    response = search(client, merged_state())
    if response is not None:
        st.session_state.state = response.state
        st.session_state.response = response
        st.session_state.pop("alternative", None)
        st.session_state.badges = []
        st.session_state.degraded = False


def assistant_panel(client: ApiClient) -> None:
    """Render the assistant in the sidebar and send the pending message, if any.

    Render it before the page widgets: a reply sets their values.
    """
    ss = st.session_state
    message = (ss.pop("pending", None) or "").strip()
    st.header("Trip assistant")
    with st.container(height=520, border=False):
        with st.chat_message("assistant"):
            st.markdown(GREETING)
        if not message and not ss.get("history"):
            for i, example in enumerate(EXAMPLES):
                st.button(
                    example, key=f"example_{i}", on_click=send_example, args=(example,)
                )
        components.chat_messages(ss.get("history", []))
        if message:
            with st.chat_message("user"):
                st.markdown(message)
            if chat(client, message) and not ss.get("unavailable"):
                components.chat_messages(ss.history[-1:], ss.degraded)
        if ss.get("unavailable"):
            st.warning("Assistant unavailable: showing basic results.")
        components.change_badge_row(ss.get("badges", []))
    st.chat_input(
        "Ask for a trip, or change this search…", key="chat", on_submit=send_typed
    )


def main() -> None:
    """Render the page; call the backend only on load, Search/Enter or a message."""
    st.set_page_config(
        page_title="WeRoad trip finder", layout="wide", initial_sidebar_state=420
    )
    ss = st.session_state
    if "client" not in ss:
        ss.client = ApiClient(get_settings().api_url)
    client = ss.client

    with st.sidebar:
        assistant_panel(client)

    st.title("WeRoad trip finder")
    if ss.pop("search_requested", False) or "state" not in ss:
        run_search(client)

    state = ss.get("state", {})
    bar, picker = st.columns([4, 3])
    with bar:
        st.text_input(
            "Search trips",
            key="query",
            placeholder="Search trips by keyword, e.g. Japan or hiking",
            label_visibility="collapsed",
            on_change=request_search,
        )
    with picker:
        st.date_input(
            "Departure dates",
            value=[],
            key="dates",
            format="YYYY-MM-DD",
            label_visibility="collapsed",
        )
        if state.get("date_from") or state.get("date_to"):
            st.caption(
                "Trips depart inside the date range."
                if state.get("date_mode") == "start"
                else "The whole trip must fit inside the date range."
            )
    with st.popover("Filters"):
        st.number_input(
            "Max price (EUR, 0 = any)", min_value=0, step=100, key="max_price"
        )
        st.number_input("Max days (0 = any)", min_value=0, step=1, key="max_days")
        st.multiselect("Continents", CONTINENTS, key="continents")
    st.button("Search", key="search", type="primary", on_click=request_search)

    active = components.change_badges({}, state)
    if active:
        st.caption(f"Showing trips for: {' · '.join(active)}")
    response = ss.get("response")
    if response is not None:
        components.results(response)


main()
