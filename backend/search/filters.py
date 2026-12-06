from datetime import date

from catalog import Departure, PhysicalRating, Trip, is_bookable
from search.state import DateMode, SearchState

_PHYSICAL_ORDER = {
    PhysicalRating.LOW: 0,
    PhysicalRating.MEDIUM: 1,
    PhysicalRating.HIGH: 2,
}


def _trip_matches(trip: Trip, state: SearchState) -> bool:
    return (
        (not state.destinations or trip.destination in state.destinations)
        and (not state.continents or trip.continent in state.continents)
        and (state.min_days is None or trip.number_of_days >= state.min_days)
        and (state.max_days is None or trip.number_of_days <= state.max_days)
        and (
            not state.travel_types
            or any(t in state.travel_types for t in trip.travel_types)
        )
        and (
            state.max_physical is None
            or _PHYSICAL_ORDER[trip.physical_rating]
            <= _PHYSICAL_ORDER[state.max_physical]
        )
    )


def _age_fits(age_band: str, age: int) -> bool:
    low, high = (int(part) for part in age_band.split("-"))
    return low <= age <= high


def _dates_fit(departure: Departure, state: SearchState) -> bool:
    if state.date_from and departure.start_date < state.date_from:
        return False
    if state.date_to:
        last = (
            departure.end_date
            if state.date_mode is DateMode.FIT
            else departure.start_date
        )
        if last > state.date_to:
            return False
    return True


def _departure_matches(departure: Departure, state: SearchState, today: date) -> bool:
    return (
        is_bookable(departure, today)
        and (state.min_price is None or departure.price_eur >= state.min_price)
        and (state.max_price is None or departure.price_eur <= state.max_price)
        and (state.travelers is None or departure.seats_left >= state.travelers)
        and (state.age is None or _age_fits(departure.age_band, state.age))
        and (not state.confirmed_only or departure.is_confirmed)
        and (not state.private_room or departure.private_room_bookable)
        and _dates_fit(departure, state)
    )


def matching_departures(trip: Trip, state: SearchState, today: date) -> list[Departure]:
    """Return the departures of `trip` that satisfy every hard filter jointly.

    Rule 1 (`is_bookable`) is applied to the same departure as every other
    filter. A trip failing a trip-level filter yields no departures. Order is
    the trip's original order.

    Args:
        trip: The trip to filter.
        state: The search state; unset fields are not checked.
        today: Demo today, passed by the caller.

    Returns:
        The matching departures, possibly empty.
    """
    if not _trip_matches(trip, state):
        return []
    return [d for d in trip.departures if _departure_matches(d, state, today)]
