"""Streamlit search page: one column whose bar sends every message to the assistant."""

import uuid
from datetime import date
from typing import Any

import components
import streamlit as st
from api_client import ApiClient, ApiError, SearchOut, Unavailable
from config import get_settings

# the continents the catalog uses (backend/catalog/continents.py); the API has no list endpoint
CONTINENTS = ["Africa", "America", "Asia", "Europe", "Oceania"]

# bar hints: the first for a fresh search, then one per follow-up, cycling
HINTS = [
    "Where to? Tell me dates, budget, interests…",
    "Want to narrow it down? Add a budget, a trip length or a mood…",
    "Anything else? Try a travel style, a group size or other dates…",
    "Not quite right? Say what to change, or ask about a trip…",
]


def page_fields() -> dict[str, Any]:
    """Read the widgets as the SearchState fields they own (the Page state)."""
    ss = st.session_state
    stored = ss.get("state", {})
    picked: tuple[date, ...] = tuple(ss.get("dates", ()))
    stored_dates = (stored.get("date_from"), stored.get("date_to"))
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
        "text": stored.get("text"),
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
    """Record a click on Search; it wins over Enter in the same rerun."""
    st.session_state.action = "search"


def entered() -> None:
    """Record Enter in the bar."""
    st.session_state.setdefault("action", "enter")


def show_state(state: dict[str, Any]) -> None:
    """Set the date and filter widgets from `state`; call before they render."""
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

    When the assistant is unavailable (ADR-0015), the message is searched as raw
    keywords instead and the history is left alone.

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
            reply = client.chat(
                {**before, **page_fields()}, history, message, session_id
            )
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
    st.session_state.message = ""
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
    stored = ss.get("state", {})
    state = {**stored, **page_fields(), "text": message, "text_synonyms": []}
    response = search(client, state)
    if response is None:
        return False
    ss.unavailable = True
    ss.message = ""
    ss.state = response.state
    ss.response = response
    ss.pop("alternative", None)
    ss.badges = []
    ss.degraded = False
    show_state(response.state)
    return True


def run_search(client: ApiClient) -> None:
    """Search the Page state over the stored state; keep everything on failure."""
    stored = st.session_state.get("state", {})
    response = search(client, {**stored, **page_fields()})
    if response is not None:
        st.session_state.state = response.state
        st.session_state.response = response
        st.session_state.pop("alternative", None)
        st.session_state.badges = []
        st.session_state.degraded = False


def main() -> None:
    """Render the page; call the backend only on load, Search/Enter or a message."""
    st.title("WeRoad trip finder")
    ss = st.session_state
    if "client" not in ss:
        ss.client = ApiClient(get_settings().api_url)
    client = ss.client

    action = ss.pop("action", None)
    message = None
    if action:
        message = (ss.get("message") or "").strip() or None
    if message:
        chat(client, message)
    elif action == "search" or "state" not in ss:
        run_search(client)

    state = ss.get("state", {})
    bar, picker = st.columns([4, 3])
    with bar:
        st.text_input(
            "Message",
            key="message",
            placeholder=HINTS[len(ss.get("history", [])) // 2 % len(HINTS)],
            label_visibility="collapsed",
            on_change=entered,
        )
        if state.get("text"):
            st.caption(f"Searching: {state['text']}")
    with picker:
        st.date_input(
            "Departure dates",
            value=(),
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

    if ss.get("unavailable"):
        st.warning("Assistant unavailable: showing basic results.")
    response = ss.get("response")
    components.chat_history(
        ss.get("history", []), ss.get("badges", []), ss.get("degraded", False)
    )
    if response is not None:
        components.results(response)


main()
