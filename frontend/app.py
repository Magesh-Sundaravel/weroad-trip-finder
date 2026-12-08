"""Streamlit search page: sidebar filters (the Page state) and a plain results list."""

from datetime import date
from typing import Any

import streamlit as st
from api_client import ApiClient, ApiError, SearchOut
from config import get_settings

PAGE_FIELDS = (
    "text",
    "date_from",
    "date_to",
    "date_mode",
    "max_price",
    "max_days",
    "confirmed_only",
)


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
    return {
        "text": text or None,
        "date_from": picked[0].isoformat() if picked else None,
        "date_to": picked[1].isoformat() if len(picked) == 2 else None,
        "date_mode": "start" if picked else "fit",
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


def main() -> None:
    """Render the page; call the backend only when the Page state changed."""
    st.title("WeRoad trip finder")
    if "client" not in st.session_state:
        st.session_state.client = ApiClient(get_settings().api_url)
    client = st.session_state.client

    page = page_fields()
    if page != st.session_state.get("last_page"):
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
    if response is not None:
        for trip in response.results:
            st.markdown(f"**{trip.title}** - {trip.destination}")
        st.markdown(f"showing {len(response.results)} of {response.total_trips} trips")


main()
