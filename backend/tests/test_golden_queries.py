"""Golden tests: the five zero-result queries of docs/data-profile.md section 10.

They run `search()` on the real `data/` catalog with Demo today = 2026-10-16.
Expected values are literals checked against the data, not recomputed.
"""

from datetime import date

import pytest

from catalog import SalesStatus, load_catalog
from config import REPO_ROOT
from search import Constraint, SearchState, search

TODAY = date(2026, 10, 16)
HIDDEN = {SalesStatus.SOLD_OUT, SalesStatus.NOT_AVAILABLE, SalesStatus.WAITING_LIST}


@pytest.fixture(scope="module")
def catalog():
    return load_catalog(REPO_ROOT / "data")


def top3(alternative):
    """(destination, first start date, first price) of the first 3 hits."""
    return [
        (h.trip.destination, str(h.departures[0].start_date), h.departures[0].price_eur)
        for h in alternative.hits[:3]
    ]


def assert_alternative(alternative, relaxed, label, expected):
    assert alternative.relaxed == relaxed
    assert alternative.label == label
    assert top3(alternative) == expected
    assert len(alternative.hits) == len(expected)


def assert_all_bookable(result):
    for alternative in result.alternatives:
        for hit in alternative.hits:
            for d in hit.departures:
                assert d.sales_status not in HIDDEN
                assert d.seats_left > 0
                assert d.start_date >= TODAY


def test_cooking_class_19_to_24_oct(catalog):
    state = SearchState(
        text="cooking class",
        text_synonyms=["cooking", "cook", "show"],
        date_from=date(2026, 10, 19),
        date_to=date(2026, 10, 24),
        date_mode="fit",
    )
    result = search(state, catalog, TODAY)

    assert result.hits == ()
    assert result.no_results is None
    # Only A: dropping cooking leaves the 19-24 Oct window empty too (rule 1).
    assert len(result.alternatives) == 1
    # Japan and Mexico rank here only through prefix matches ("class" in
    # "classic", "show" in "show you"); the date ranking ignores text score.
    assert_alternative(
        result.alternatives[0],
        Constraint.DATES,
        "Keep cooking class, change dates",
        [
            ("Madagascar", "2026-10-30", 1799),
            ("Japan", "2026-11-04", 3209),
            ("Mexico", "2026-11-08", 2049),
        ],
    )
    assert_all_bookable(result)


def test_beach_holiday_under_600(catalog):
    state = SearchState(travel_types=["Beach Life"], max_price=600)
    result = search(state, catalog, TODAY)

    assert result.hits == ()
    a, b = result.alternatives
    assert_alternative(
        a,
        Constraint.BUDGET,
        "Keep Beach Life, change budget",
        [
            ("Albania", "2027-06-23", 1059),
            ("Cabo Verde", "2027-02-21", 1089),
            ("Dominican Republic", "2026-12-19", 1229),
        ],
    )
    assert_alternative(
        b,
        Constraint.TRAVEL_TYPES,
        "Keep under €600, change travel types",
        [
            ("Greece", "2026-10-17", 299),
            ("Denmark", "2026-10-24", 339),
            ("Poland", "2026-10-31", 299),
        ],
    )
    assert_all_bookable(result)


def test_japan_in_august_2027(catalog):
    state = SearchState(
        destinations=["Japan"],
        date_from=date(2027, 8, 1),
        date_to=date(2027, 8, 31),
        date_mode="start",
    )
    result = search(state, catalog, TODAY)

    assert result.hits == ()
    a, b = result.alternatives
    assert_alternative(
        a,
        Constraint.DATES,
        "Keep Japan, change dates",
        [("Japan", "2027-03-15", 2799)],
    )
    # Nearest Japan departures first: 2027-03-15, then 2027-02-22.
    assert [str(d.start_date) for d in a.hits[0].departures[:2]] == [
        "2027-03-15",
        "2027-02-22",
    ]
    assert_alternative(
        b,
        Constraint.DESTINATION,
        "Keep 2027-08-01 to 2027-08-31, change destination",
        [("Uzbekistan", "2027-08-22", 1479)],
    )
    assert_all_bookable(result)


def test_trip_of_5_days_or_less_in_asia(catalog):
    state = SearchState(max_days=5, continents=["Asia"])
    result = search(state, catalog, TODAY)

    assert result.hits == ()
    a, b = result.alternatives
    assert_alternative(
        a,
        Constraint.DURATION,
        "Keep Asia, change duration",
        [
            ("Maldives", "2026-12-29", 1609),
            ("Indonesia", "2027-01-02", 1039),
            ("Nepal", "2026-10-28", 1429),
        ],
    )
    assert [str(d.start_date) for d in a.hits[0].departures[:2]] == [
        "2026-12-29",
        "2027-01-06",
    ]
    assert_alternative(
        b,
        Constraint.CONTINENT,
        "Keep up to 5 days, change continent",
        [
            ("Greece", "2026-10-17", 299),
            ("Denmark", "2026-10-24", 339),
            ("Romania", "2026-10-25", 719),
        ],
    )
    assert_all_bookable(result)


def test_safari_under_1500(catalog):
    state = SearchState(travel_types=["Safari"], max_price=1500)
    result = search(state, catalog, TODAY)

    assert result.hits == ()
    a, b = result.alternatives
    # Only two Safari trips are bookable, so A has two hits, not three.
    assert_alternative(
        a,
        Constraint.BUDGET,
        "Keep Safari, change budget",
        [("South Africa", "2027-05-14", 2979), ("Tanzania", "2027-05-11", 3329)],
    )
    assert [str(d.start_date) for d in a.hits[0].departures[:2]] == [
        "2027-05-14",
        "2027-06-09",
    ]
    assert_alternative(
        b,
        Constraint.TRAVEL_TYPES,
        "Keep under €1,500, change travel types",
        [
            ("Greece", "2026-10-17", 299),
            ("Denmark", "2026-10-24", 339),
            ("Romania", "2026-10-25", 719),
        ],
    )
    assert_all_bookable(result)
