"""Render helpers: trip cards, the zero-results block, history and Change badges. They show what the backend returned."""

from collections.abc import Callable
from typing import Any

import streamlit as st
from api_client import DepartureOut, SearchOut, TripOut

EFFORT = {"LOW": "Low effort", "MEDIUM": "Medium effort", "HIGH": "High effort"}
LIST_FIELDS = ("destinations", "continents", "travel_types")
VALUE_FORMATS = {
    "date_from": "From {}",
    "date_to": "Until {}",
    "min_days": "Min {} days",
    "max_days": "Max {} days",
    "min_price": "Min €{}",
    "max_price": "Max €{}",
    "travelers": "Travelers: {}",
    "age": "Age {}",
    "sort": "Sort by {}",
}
FLAG_LABELS = {"confirmed_only": "Confirmed only", "private_room": "Private room"}


def change_badges(before: dict[str, Any], after: dict[str, Any]) -> list[str]:
    """Return readable labels for the SearchState fields the turn set or changed.

    Internal fields (text synonyms, date mode) and fields that were cleared get none.
    """

    def changed(field: str) -> Any:
        value = after.get(field)
        return None if value in (None, [], {}) or value == before.get(field) else value

    badges = [changed("text")]
    badges += [", ".join(changed(f) or []) for f in LIST_FIELDS]
    badges += [
        mood.capitalize()
        for mood, score in (after.get("moods") or {}).items()
        if (before.get("moods") or {}).get(mood) != score
    ]
    badges += [EFFORT.get(changed("max_physical"))]
    values = {f: changed(f) for f in VALUE_FORMATS}
    badges += [
        VALUE_FORMATS[f].format(v) if v is not None else None for f, v in values.items()
    ]
    badges += [label for f, label in FLAG_LABELS.items() if changed(f) is True]
    return [b for b in badges if b]


def chat_history(
    history: list[dict[str, str]],
    badges: list[str],
    degraded: bool,
    expanded: bool,
) -> None:
    """Render the conversation in an expander, with the last reply's Change badges."""
    if not history:
        return
    with st.expander(f"Conversation ({len(history)} messages)", expanded=expanded):
        for i, entry in enumerate(history):
            with st.chat_message(entry["role"]):
                if degraded and i == len(history) - 1:
                    st.warning(entry["text"])
                else:
                    st.markdown(entry["text"])
        if badges:
            st.markdown(" ".join(f":blue-badge[{b}]" for b in badges))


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


def results(
    response: SearchOut,
    assistant: bool,
    refine: Callable[[], None],
    send_message: Callable[[str], None],
) -> None:
    """Render trips, or the no-match prompt with Alternatives and Suggestions."""
    if not response.results:
        st.markdown("**No exact match**")
        if not assistant:
            st.button("Refine with AI", key="refine", type="primary", on_click=refine)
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
