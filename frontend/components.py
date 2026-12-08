"""Render helpers: trip cards and the zero-results block. They show what the backend returned."""

from collections.abc import Callable

import streamlit as st
from api_client import DepartureOut, SearchOut, TripOut

NO_MATCH_MESSAGE = "I found no exact match for my search. Please help me find trips."


def departure_line(departure: DepartureOut) -> str:
    """Return one departure as a line: dates, price, seats."""
    line = (
        f"{departure.start_date.isoformat()} to {departure.end_date.isoformat()}"
        f" - €{departure.price_eur} - {departure.seats_left} seats left"
    )
    if departure.sales_status == "ALMOST_FULL":
        line += f" (only {departure.seats_left} seats left)"
    return line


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
        if st.button("Ask the assistant", key="no_match"):
            send_message(NO_MATCH_MESSAGE)
        for alternative in response.alternatives:
            st.markdown(f"### {alternative.label}")
            for trip in alternative.results:
                trip_card(trip)
        if not response.alternatives and response.no_results is not None:
            removable = ", ".join(
                f.replace("_", " ") for f in response.no_results.suggest_remove
            )
            st.markdown(f"Try removing: {removable}")
        for i, text in enumerate(response.suggestions):
            if st.button(text, key=f"suggestion_{i}"):
                send_message(text)
        return
    for trip in response.results[:10]:
        trip_card(trip)
    st.markdown(
        f"showing {min(len(response.results), 10)} of {response.total_trips} trips"
    )
