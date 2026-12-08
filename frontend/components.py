"""Render helpers: trip cards, the zero-results block, history and Change badges. They show what the backend returned."""

from collections.abc import Callable
from typing import Any

import streamlit as st
from api_client import AlternativeOut, DepartureOut, SearchOut, TripOut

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


def seats_label(departure: DepartureOut) -> str:
    """Return the seats text, with the hurry label on ALMOST_FULL."""
    prefix = "only " if departure.sales_status == "ALMOST_FULL" else ""
    return f"{prefix}{departure.seats_left} seats left"


def departure_line(departure: DepartureOut) -> str:
    """Return one departure as a line: dates, price, seats."""
    seats = seats_label(departure)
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


def trips_tab(trips: list[TripOut], total: int) -> None:
    """Render a grid of trip cards, three per row, with the departure count."""
    st.markdown(f"**{total} trips found**")
    for i in range(0, len(trips), 3):
        for col, trip in zip(st.columns(3), trips[i : i + 3]):
            with col, st.container(border=True):
                st.markdown(f"**{trip.title}**")
                facts = [f"{trip.number_of_days} days"]
                if trip.rating is not None:
                    facts.append(f"rating {trip.rating.value} ({trip.rating.count})")
                st.markdown(" | ".join(facts))
                if trip.departures:
                    st.markdown(f"From €{min(d.price_eur for d in trip.departures)}")
                st.markdown(f"{len(trip.departures)} departures")
    st.markdown(f"showing {len(trips)} of {total} trips")


def departures_tab(trips: list[TripOut], sort: str | None) -> None:
    """Render every returned departure: by price for `price`, else by start date under month headings."""
    by_price = sort == "price"
    pairs = sorted(
        ((d, t) for t in trips for d in t.departures),
        key=lambda p: (
            (p[0].price_eur, p[0].start_date) if by_price else p[0].start_date
        ),
    )
    st.markdown(f"**{len(pairs)} departures found**")
    month = None
    for d, trip in pairs:
        if not by_price and (d.start_date.year, d.start_date.month) != month:
            month = (d.start_date.year, d.start_date.month)
            st.markdown(f"### {d.start_date:%B %Y}")
        with st.container(border=True):
            days = (d.end_date - d.start_date).days + 1
            st.markdown(
                f"**{d.start_date.day} {d.start_date:%b}".upper() + f"** - {trip.title}"
            )
            st.markdown(
                f"{d.start_date.isoformat()} → {d.end_date.isoformat()} ({days} days)"
            )
            st.markdown(f"{seats_label(d)} - €{d.price_eur}")


def pick_alternative(index: int) -> None:
    """Show the trips of one Alternative; no backend call."""
    st.session_state.alternative = index


def alternatives_block(alternatives: list[AlternativeOut]) -> None:
    """Render one button per Alternative and the trips of the picked one."""
    if not alternatives:
        return
    picked = st.session_state.get("alternative")
    st.markdown("Pick an option to see its trips")
    for i, alt in enumerate(alternatives):
        mark = "● " if picked == i else ""
        st.button(
            f"{mark}:blue[{alt.label}]",
            key=f"alternative_{i}",
            on_click=pick_alternative,
            args=(i,),
        )
    if picked is not None and picked < len(alternatives):
        for trip in alternatives[picked].results:
            trip_card(trip)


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
        alternatives_block(response.alternatives)
        labels = {alt.label for alt in response.alternatives}
        extra = [t for t in response.suggestions if t not in labels]
        for i, text in enumerate(extra):
            st.button(text, key=f"suggestion_{i}", on_click=send_message, args=(text,))
        if not response.suggestions and response.no_results is not None:
            removable = ", ".join(
                f.replace("_", " ") for f in response.no_results.suggest_remove
            )
            st.markdown(f"Try removing: {removable}")
        return
    shown = response.results[:10]
    trips, departures = st.tabs(["Trips", "Departures"])
    with trips:
        trips_tab(shown, response.total_trips)
    with departures:
        departures_tab(shown, response.state.get("sort"))
