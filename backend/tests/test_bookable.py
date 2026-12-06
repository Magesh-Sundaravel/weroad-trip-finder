from datetime import date, timedelta

import pytest

from catalog import SalesStatus, get_catalog
from catalog.bookable import bookable_departures, is_bookable
from catalog.models import Departure

TODAY = date(2026, 10, 16)
HIDDEN = {SalesStatus.SOLD_OUT, SalesStatus.NOT_AVAILABLE, SalesStatus.WAITING_LIST}


def _dep(
    status: SalesStatus = SalesStatus.CONFIRMED,
    seats_left: int = 5,
    start: date = TODAY,
    id_: str = "1-1",
) -> Departure:
    return Departure.model_validate(
        {
            "id": id_,
            "startingDate": start,
            "endingDate": start,
            "priceEur": 100,
            "salesStatus": status,
            "isConfirmed": True,
            "maxPax": 12,
            "seatsLeft": seats_left,
            "paxBooked": 0,
            "privateRoomBookable": True,
            "isWomenOnly": False,
            "ageBand": "25-35",
        }
    )


@pytest.mark.parametrize("status", list(SalesStatus))
def test_status_decides_bookable_even_with_seats_left(status: SalesStatus) -> None:
    assert is_bookable(_dep(status=status, seats_left=3), TODAY) is (
        status not in HIDDEN
    )


def test_departure_starting_today_is_bookable() -> None:
    assert is_bookable(_dep(start=TODAY), TODAY)


def test_departure_starting_yesterday_is_not_bookable() -> None:
    assert not is_bookable(_dep(start=TODAY - timedelta(days=1)), TODAY)


def test_departure_with_no_seats_left_is_not_bookable() -> None:
    assert not is_bookable(_dep(seats_left=0), TODAY)


def test_bookable_departures_keeps_only_bookable_in_original_order() -> None:
    trip = get_catalog().trips[0]
    deps = [
        _dep(id_="a", start=TODAY + timedelta(days=9)),
        _dep(id_="b", status=SalesStatus.SOLD_OUT),
        _dep(id_="c", start=TODAY),
        _dep(id_="d", seats_left=0),
        _dep(id_="e", start=TODAY + timedelta(days=1)),
    ]
    trip = trip.model_copy(update={"departures": deps})

    assert [d.id for d in bookable_departures(trip, TODAY)] == ["a", "c", "e"]


def test_real_data_at_demo_today_has_330_bookable_of_500() -> None:
    trips = get_catalog().trips
    bookable = [d for t in trips for d in bookable_departures(t, TODAY)]

    assert sum(len(t.departures) for t in trips) == 500
    assert len(bookable) == 330
    assert not any(d.sales_status in HIDDEN for d in bookable)
    assert all(bookable_departures(t, TODAY) for t in trips)
