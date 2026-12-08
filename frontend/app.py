"""Streamlit search page: sidebar filters (the Page state) and a plain results list."""

from datetime import date
from typing import Any

import components
import streamlit as st
from api_client import ApiClient, ApiError, SearchOut
from config import get_settings


def page_fields() -> dict[str, Any]:
    """Read the sidebar widgets as the SearchState fields they own."""
    st.sidebar.header("Search")
    text = st.sidebar.text_input("Search text", key="text")
    picked: tuple[date, ...] = tuple(
        st.sidebar.date_input("Departure start date", value=(), key="dates")
    )
    max_price = st.sidebar.number_input(
        "Max price (EUR, 0 = any)", min_value=0, step=100, key="max_price"
    )
    max_days = st.sidebar.number_input(
        "Max days (0 = any)", min_value=0, step=1, key="max_days"
    )
    confirmed = st.sidebar.checkbox("Confirmed departures only", key="confirmed_only")
    date_from = picked[0].isoformat() if picked else None
    date_to = picked[1].isoformat() if len(picked) == 2 else None
    stored = st.session_state.get("state", {})
    unchanged = (date_from, date_to) == (stored.get("date_from"), stored.get("date_to"))
    mode = stored["date_mode"] if picked and unchanged else "start" if picked else "fit"
    return {
        "text": text or None,
        "date_from": date_from,
        "date_to": date_to,
        "date_mode": mode,
        "max_price": max_price or None,
        "max_days": max_days or None,
        "confirmed_only": True if confirmed else None,
    }


def search(client: ApiClient, state: dict[str, Any]) -> SearchOut | None:
    """Call `/search` with a spinner; show an error and return None on failure."""
    try:
        with st.spinner("Searching..."):
            return client.search(state)
    except ApiError as exc:
        st.error(str(exc))
        return None


def send_message(text: str) -> None:
    """Park a message; `main` sends it to `/chat` before the widgets render."""
    st.session_state.pending_message = text


def show_state(state: dict[str, Any]) -> None:
    """Set the sidebar widgets from `state`; call before they render."""
    st.session_state.text = state.get("text") or ""
    st.session_state.dates = tuple(
        date.fromisoformat(d)
        for d in (state.get("date_from"), state.get("date_to"))
        if d
    )
    st.session_state.max_price = state.get("max_price") or 0
    st.session_state.max_days = state.get("max_days") or 0
    st.session_state.confirmed_only = bool(state.get("confirmed_only"))


def chat(client: ApiClient, message: str) -> bool:
    """Send `message` to `/chat`; on success replace the state, results and history.

    Returns:
        True when the backend replied; on failure an error is shown, nothing changes.
    """
    history = st.session_state.setdefault("history", [])
    before = st.session_state.get("state", {})
    try:
        with st.spinner("Thinking..."):
            reply = client.chat(before, history, message)
    except ApiError as exc:
        st.error(str(exc))
        return False
    st.session_state.history = history + [
        {"role": "user", "text": message},
        {"role": "assistant", "text": reply.message},
    ]
    st.session_state.degraded = reply.degraded
    st.session_state.badges = components.changed_fields(before, reply.state)
    st.session_state.state = reply.state
    st.session_state.response = reply
    show_state(reply.state)
    return True


def main() -> None:
    """Render the page; call the backend only when the Page state changed."""
    st.title("WeRoad trip finder")
    if "client" not in st.session_state:
        st.session_state.client = ApiClient(get_settings().api_url)
    client = st.session_state.client

    message = st.session_state.pop("pending_message", None)
    sent = message is not None and chat(client, message)

    page = page_fields()
    if sent:
        st.session_state.last_page = page
    elif page != st.session_state.get("last_page"):
        st.session_state.last_page = page
        stored = st.session_state.get("state", {})
        response = search(client, {**stored, **page})
        if response is not None:
            st.session_state.state = response.state
            st.session_state.response = response

    state = st.session_state.get("state", {})
    st.sidebar.caption(
        "Dates match the departure start date only."
        if state.get("date_mode") == "start"
        else "Dates match the whole trip: it must fit inside the range."
    )
    response = st.session_state.get("response")
    results_column, chat_column = st.columns([2, 1])
    with results_column:
        if response is not None:
            components.results(response, send_message)
    with chat_column:
        components.chat_panel(
            st.session_state.get("history", []),
            st.session_state.get("badges", []),
            st.session_state.get("degraded", False),
            send_message,
        )


main()
