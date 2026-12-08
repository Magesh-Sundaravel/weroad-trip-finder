"""Streamlit search page: one column with a search bar that can become the assistant input."""

from datetime import date
from typing import Any

import components
import streamlit as st
from api_client import ApiClient, ApiError, SearchOut
from config import get_settings

# the continents the catalog uses (backend/catalog/continents.py); the API has no list endpoint
CONTINENTS = ["Africa", "America", "Asia", "Europe", "Oceania"]


def page_fields() -> dict[str, Any]:
    """Read the widgets as the SearchState fields they own (the Page state)."""
    ss = st.session_state
    stored = ss.get("state", {})
    # in assistant mode the bar is a message box; the search text stays as stored
    text = stored.get("text") if ss.mode == "assistant" else ss.get("text")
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
        "text": text or None,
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


def send_message(text: str) -> None:
    """Park a message and enter assistant mode; `main` sends it to `/chat`."""
    st.session_state.pending_message = text
    st.session_state.mode = "assistant"


def refine() -> None:
    """Turn the bar into the assistant input; no backend call."""
    st.session_state.mode = "assistant"


def back() -> None:
    """Turn the bar back into the search box, showing the stored search text; clear the conversation."""
    st.session_state.mode = "normal"
    st.session_state.history = []
    st.session_state.badges = []
    st.session_state.degraded = False
    st.session_state.text = st.session_state.get("state", {}).get("text") or ""


def request_search() -> None:
    """Record a click on Search; it wins over Enter in the same rerun."""
    st.session_state.action = "search"


def entered() -> None:
    """Record Enter in the bar."""
    st.session_state.setdefault("action", "enter")


def show_state(state: dict[str, Any]) -> None:
    """Set the widgets from `state`; call before they render."""
    st.session_state.text = state.get("text") or ""
    st.session_state.dates = tuple(
        date.fromisoformat(d)
        for d in (state.get("date_from"), state.get("date_to"))
        if d
    )
    st.session_state.max_price = state.get("max_price") or 0
    st.session_state.max_days = state.get("max_days") or 0
    st.session_state.continents = list(state.get("continents") or [])


def chat(client: ApiClient, message: str, state: dict[str, Any] | None = None) -> bool:
    """Send `message` to `/chat`; on success replace the state, results and history.

    Args:
        client: The backend client.
        message: The user message.
        state: The state to send; the stored state when omitted.

    Returns:
        True when the backend replied; on failure an error is shown, nothing changes.
    """
    history = st.session_state.setdefault("history", [])
    before = st.session_state.get("state", {})
    with st.status("Understanding your search...") as status:
        try:
            reply = client.chat(before if state is None else state, history, message)
        except ApiError as exc:
            status.update(label="Search failed", state="error")
            st.error(str(exc))
            return False
        status.update(label="Search complete", state="complete")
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
    ss.setdefault("mode", "normal")

    action = ss.pop("action", None)
    message = ss.pop("pending_message", None)
    if action == "enter" and ss.mode == "assistant":
        message = (ss.get("message") or "").strip() or None
    from_bar = action == "search" or (action == "enter" and ss.mode == "normal")
    bar_text = (
        (ss.get("text") or "").strip() if from_bar and ss.mode == "normal" else ""
    )
    stored = ss.get("state", {})
    if message:
        chat(client, message)
    elif bar_text and bar_text != (stored.get("text") or ""):
        # a new query goes to the LLM; it turns the words into the state
        chat(client, bar_text, {**stored, **page_fields(), "text": None})
    elif from_bar or "state" not in ss:
        run_search(client)

    state = ss.get("state", {})
    assistant = ss.mode == "assistant"
    bar, picker = st.columns([4, 3])
    with bar:
        if assistant:
            st.text_input(
                "Message",
                key="message",
                placeholder="Tell me more: dates, budget, interests…",
                label_visibility="collapsed",
                on_change=entered,
            )
            if state.get("text"):
                st.caption(f"Searching: {state['text']}")
        else:
            st.text_input(
                "Search",
                key="text",
                placeholder="Where do you want to go?",
                label_visibility="collapsed",
                on_change=entered,
            )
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

    response = ss.get("response")
    if assistant:
        st.button("Back to normal search", key="back", on_click=back)
    elif response is not None and response.results:
        st.button("Refine with AI", key="refine", on_click=refine)
    components.chat_history(
        ss.get("history", []),
        ss.get("badges", []),
        ss.get("degraded", False),
        assistant,
    )
    if response is not None:
        components.results(response, assistant, refine, send_message)


main()
