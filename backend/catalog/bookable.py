from datetime import date

from catalog.models import Departure, SalesStatus, Trip

_HIDDEN_STATUSES = frozenset(
    {SalesStatus.SOLD_OUT, SalesStatus.NOT_AVAILABLE, SalesStatus.WAITING_LIST}
)


def is_bookable(departure: Departure, today: date) -> bool:
    """Return whether a departure may be shown and booked (ADR-0002).

    Args:
        departure: The departure to check.
        today: Demo today, passed by the caller; no clock is read here.

    Returns:
        True if the status is not SOLD_OUT, NOT_AVAILABLE or WAITING_LIST,
        seats are left, and it starts on or after `today`.
    """
    return (
        departure.sales_status not in _HIDDEN_STATUSES
        and departure.seats_left > 0
        and departure.start_date >= today
    )


def bookable_departures(trip: Trip, today: date) -> list[Departure]:
    """Return a trip's bookable departures, in the trip's original order.

    Args:
        trip: The trip whose departures to filter.
        today: Demo today, passed by the caller; no clock is read here.

    Returns:
        The departures for which `is_bookable` is true.
    """
    return [d for d in trip.departures if is_bookable(d, today)]
