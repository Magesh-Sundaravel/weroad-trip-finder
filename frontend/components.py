"""Render helpers: trip tiles, the zero-results block, history and Change badges. They show what the backend returned."""

from datetime import date
from typing import Any

import streamlit as st
from api_client import AlternativeOut, ClosestTripOut, DepartureOut, SearchOut, TripOut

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
) -> None:
    """Render the conversation in an expander, with the last reply's Change badges."""
    if not history:
        return
    with st.expander(f"Conversation ({len(history)} messages)", expanded=True):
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
        f"{short_date(departure.start_date)} to {short_date(departure.end_date)}"
        f" - €{departure.price_eur} - {seats}"
    )


def trip_tile(trip: TripOut, note: str | None = None) -> None:
    """Render one trip in the grid: what decides a booking, a See trip link, the dates."""
    st.markdown(f"**{trip.title}**")
    if note:
        st.markdown(f":orange[{note}]")
    st.markdown(f":gray[{trip.destination_label} · {trip.destination}]")
    facts = [f"{trip.number_of_days} days"]
    if trip.rating is not None:
        facts.append(f"⭐ {trip.rating.value} ({trip.rating.count})")
    st.markdown(" · ".join(facts))
    st.markdown(
        f":blue[{trip.travel_style}] · "
        f":orange[{EFFORT.get(trip.physical_rating, trip.physical_rating)}]"
    )
    if not trip.departures:
        return
    next_departure = min(trip.departures, key=lambda d: d.start_date)
    st.markdown(
        f"📅 Next: {short_date(next_departure.start_date)} - "
        f"{short_date(next_departure.end_date)} · {seats_label(next_departure)}"
    )
    st.markdown(f"From  \n**€{min(d.price_eur for d in trip.departures)}**")
    st.link_button("See trip", trip.url, type="primary", use_container_width=True)
    with st.expander(f"See {len(trip.departures)} departure dates"):
        for departure in trip.departures:
            st.markdown(f"- {departure_line(departure)}")


def short_date(day: date) -> str:
    """Return a date as "3 Nov 2026"."""
    return f"{day.day} {day:%b %Y}"


def trip_grid(trips: list[TripOut]) -> None:
    """Render trip tiles, three per row."""
    for i in range(0, len(trips), 3):
        for col, trip in zip(st.columns(3), trips[i : i + 3]):
            with col, st.container(border=True):
                trip_tile(trip)


def trips_tab(trips: list[TripOut], total: int) -> None:
    """Render the trip grid with the trip count."""
    st.markdown(f"**{total} trips found**")
    trip_grid(trips)
    st.markdown(f"showing {len(trips)} of {total} trips")


def departures_tab(trips: list[TripOut], total: int, sort: str | None) -> None:
    """Render every returned departure, with the total: by price for `price`, else by start date under month headings."""
    by_price = sort == "price"
    pairs = sorted(
        ((d, t) for t in trips for d in t.departures),
        key=lambda p: (
            (p[0].price_eur, p[0].start_date) if by_price else p[0].start_date
        ),
    )
    st.markdown(f"**{total} departures found**")
    month = None
    for d, trip in pairs:
        if not by_price and (d.start_date.year, d.start_date.month) != month:
            month = (d.start_date.year, d.start_date.month)
            st.markdown(f"### {d.start_date:%B %Y}")
        with st.container(border=True):
            days = (d.end_date - d.start_date).days + 1
            info, action = st.columns([4, 1], vertical_alignment="center")
            with info:
                st.markdown(
                    f":red[**{d.start_date.day} {d.start_date:%b}**]  ·  **{trip.title}**"
                )
                st.markdown(
                    f"📅 {short_date(d.start_date)} → {short_date(d.end_date)} "
                    f":gray[({days} days)]"
                )
                seats_color = "orange" if d.sales_status == "ALMOST_FULL" else "green"
                st.markdown(f":{seats_color}[{seats_label(d)}] · **€{d.price_eur}**")
            with action:
                st.link_button(
                    "See trip", trip.url, type="primary", use_container_width=True
                )
    st.markdown(f"showing {len(pairs)} of {total} departures")


def trips_and_departures(
    trips: list[TripOut], total: int, total_departures: int, sort: str | None
) -> None:
    """Render the Trips and Departures tabs for a list of trips."""
    trips_view, departures_view = st.tabs(["Trips", "Departures"])
    with trips_view:
        trips_tab(trips, total)
    with departures_view:
        departures_tab(trips, total_departures, sort)


def closest_block(closest: list[ClosestTripOut]) -> None:
    """Render the closest trips, each with the filters it doesn't match."""
    if not closest:
        return
    st.markdown("These trips come closest")
    for col, close in zip(st.columns(3), closest):
        with col, st.container(border=True):
            trip_tile(close.trip, close.label)


def pick_alternative(index: int) -> None:
    """Show the trips of one Alternative; no backend call."""
    st.session_state.alternative = index


def alternatives_block(
    alternatives: list[AlternativeOut], sort: str | None = None
) -> None:
    """Render one button per Alternative and the trips of the picked one, at first the first."""
    if not alternatives:
        return
    picked = st.session_state.get("alternative", 0)
    st.markdown("These trips come closest. Pick what to change:")
    for i, alt in enumerate(alternatives):
        mark = "● " if picked == i else ""
        st.button(
            f"{mark}:blue[{alt.label}]",
            key=f"alternative_{i}",
            on_click=pick_alternative,
            args=(i,),
        )
    shown = alternatives[picked].results
    count = sum(len(t.departures) for t in shown)
    trips_and_departures(shown, len(shown), count, sort)


def results(response: SearchOut) -> None:
    """Render trips, or the no-match prompt with its Alternatives or closest trips."""
    if not response.results:
        st.markdown("**No exact match**")
        alternatives_block(response.alternatives, response.state.get("sort"))
        closest_block(response.closest)
        return
    trips_and_departures(
        response.results[:10],
        response.total_trips,
        response.total_departures,
        response.state.get("sort"),
    )
