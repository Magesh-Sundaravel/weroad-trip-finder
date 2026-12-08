"""Render helpers: trip cards and the zero-results block. They show what the backend returned."""

from collections.abc import Callable
from typing import Any

import streamlit as st
from api_client import DepartureOut, SearchOut, TripOut

NO_MATCH_MESSAGE = "I found no exact match for my search. Please help me find trips."


def changed_fields(before: dict[str, Any], after: dict[str, Any]) -> list[str]:
    """Return the SearchState fields whose value differs; unset and empty are equal."""

    def unset(value: Any) -> Any:
        return None if value in (None, [], {}) else value

    return sorted(
        field
        for field in before.keys() | after.keys()
        if unset(before.get(field)) != unset(after.get(field))
    )


def chat_panel(
    history: list[dict[str, str]],
    badges: list[str],
    degraded: bool,
    send_message: Callable[[str], None],
) -> None:
    """Render the chat history, the last reply's Change badges and the input."""
    for i, entry in enumerate(history):
        with st.chat_message(entry["role"]):
            if degraded and i == len(history) - 1:
                st.warning(entry["text"])
            else:
                st.markdown(entry["text"])
    if badges:
        st.markdown(" ".join(f":blue-badge[{b.replace('_', ' ')}]" for b in badges))
    st.chat_input(
        "Ask the assistant",
        key="chat_input",
        on_submit=lambda: send_message(st.session_state.chat_input),
    )


def departure_line(departure: DepartureOut) -> str:
    """Return one departure as a line: dates, price, seats."""
    seats = (
        f"only {departure.seats_left} seats left"
        if departure.sales_status == "ALMOST_FULL"
        else f"{departure.seats_left} seats left"
    )
    return (
        f"{departure.start_date.isoformat()} to {departure.end_date.isoformat()}"
        f" - €{departure.price_eur} - {seats}"
    )


def trip_card(trip: TripOut) -> None:
    """Render one trip with its returned departures nested."""
    with st.container(border=True):
        st.markdown(f"**{trip.title}** - {trip.destination}")
        facts = [f"{trip.number_of_days} days"]
        if trip.rating is not None:
            facts.append(f"rating {trip.rating.value} ({trip.rating.count})")
        if trip.departures:
            facts.append(f"from €{min(d.price_eur for d in trip.departures)}")
        st.markdown(" | ".join(facts))
        for departure in trip.departures:
            st.markdown(f"- {departure_line(departure)}")


def results(response: SearchOut, send_message: Callable[[str], None]) -> None:
    """Render trips, or the no-match prompt with Alternatives and Suggestions."""
    if not response.results:
        st.markdown("**No exact match — ask the assistant**")
        st.button(
            "Ask the assistant",
            key="no_match",
            on_click=send_message,
            args=(NO_MATCH_MESSAGE,),
        )
        alternatives = {a.label: a for a in response.alternatives}
        for i, text in enumerate(response.suggestions):
            st.button(text, key=f"suggestion_{i}", on_click=send_message, args=(text,))
            if text in alternatives:
                for trip in alternatives[text].results:
                    trip_card(trip)
        if not response.suggestions and response.no_results is not None:
            removable = ", ".join(
                f.replace("_", " ") for f in response.no_results.suggest_remove
            )
            st.markdown(f"Try removing: {removable}")
        return
    for trip in response.results[:10]:
        trip_card(trip)
    st.markdown(
        f"showing {min(len(response.results), 10)} of {response.total_trips} trips"
    )
