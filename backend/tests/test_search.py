import json
from datetime import date

import pytest

from catalog import Catalog, Trip, load_catalog
from config import REPO_ROOT
from search import NoResults, SearchState, search

TODAY = date(2026, 10, 16)
REAL_DATA = REPO_ROOT / "data"


def dep(id_: str, start: str = "2026-11-10", days: int = 5, **overrides: object):
    start_date = date.fromisoformat(start)
    base = {
        "id": id_,
        "startingDate": start,
        "endingDate": date.fromordinal(start_date.toordinal() + days - 1).isoformat(),
        "priceEur": 1000,
        "basePriceEur": None,
        "salesStatus": "CONFIRMED",
        "isConfirmed": True,
        "maxPax": 12,
        "seatsLeft": 5,
        "paxBooked": 7,
        "privateRoomBookable": True,
        "isWomenOnly": False,
        "ageBand": "25-35",
    }
    return base | overrides


def trip(id_: int, departures: list[dict], **overrides: object) -> dict:
    base = {
        "id": id_,
        "slug": f"trip-{id_}",
        "url": f"https://example.com/trip-{id_}",
        "title": f"Trip {id_}",
        "destination": "Italy",
        "continent": "Europe",
        "destinationLabel": "Naples",
        "numberOfDays": 5,
        "startingPlace": "Naples",
        "endingPlace": "Naples",
        "travelStyle": "Classic",
        "travelTypes": ["City Escape"],
        "moods": {"party": 30},
        "physicalRating": "LOW",
        "description": "Desc",
        "itinerary": [{"day": 1, "title": "Welcome", "highlights": []}],
        "tours": departures,
    }
    return base | overrides


def catalog_of(*trips: dict) -> Catalog:
    return Catalog(trips=tuple(Trip.model_validate(t) for t in trips), faqs=())


def run(catalog: Catalog, **state: object):
    return search(SearchState(**state), catalog, TODAY)


def hit_ids(result) -> list[int]:
    return [h.trip.id for h in result.hits]


def dep_ids(result) -> list[str]:
    return [d.id for h in result.hits for d in h.departures]


@pytest.mark.parametrize("status", ["SOLD_OUT", "NOT_AVAILABLE", "WAITING_LIST"])
def test_hidden_statuses_never_appear_even_with_seats(status):
    cat = catalog_of(trip(1, [dep("a", salesStatus=status, seatsLeft=4), dep("b")]))
    assert dep_ids(run(cat)) == ["b"]


def test_started_and_zero_seat_departures_never_appear():
    cat = catalog_of(
        trip(1, [dep("old", start="2026-10-15"), dep("full", seatsLeft=0)]),
    )
    result = run(cat)
    assert result.hits == ()
    assert result.total_trips == 0
    assert result.total_departures == 0
    assert result.alternatives == ()
    assert result.no_results == NoResults()  # nothing set, so nothing to remove


def test_departure_starting_today_is_bookable():
    cat = catalog_of(trip(1, [dep("a", start="2026-10-16")]))
    assert dep_ids(run(cat)) == ["a"]


def test_joint_filtering_needs_one_departure_with_both():
    cat = catalog_of(
        trip(
            1,
            [
                dep("cheap-oct", start="2026-10-20", priceEur=500),
                dep("dear-dec", start="2026-12-05", priceEur=2000),
            ],
        ),
        trip(2, [dep("cheap-dec", start="2026-12-05", priceEur=500)]),
    )
    result = run(
        cat, max_price=1000, date_from=date(2026, 12, 1), date_to=date(2026, 12, 31)
    )
    assert hit_ids(result) == [2]
    assert dep_ids(result) == ["cheap-dec"]


def test_fit_and_start_modes_differ_on_the_same_data():
    cat = catalog_of(trip(1, [dep("a", start="2026-10-20", days=5)]))  # 20-24
    window = {"date_from": date(2026, 10, 19), "date_to": date(2026, 10, 22)}
    assert run(cat, **window).hits == ()
    assert hit_ids(run(cat, **window, date_mode="start")) == [1]


@pytest.mark.parametrize("mode", ["fit", "start"])
def test_one_sided_windows(mode):
    cat = catalog_of(trip(1, [dep("a", start="2026-10-20", days=5)]))
    assert hit_ids(run(cat, date_from=date(2026, 10, 20), date_mode=mode)) == [1]
    assert run(cat, date_from=date(2026, 10, 21), date_mode=mode).hits == ()
    assert hit_ids(run(cat, date_to=date(2026, 10, 24), date_mode=mode)) == [1]
    assert run(cat, date_to=date(2026, 10, 19), date_mode=mode).hits == ()


@pytest.mark.parametrize(
    ("age", "matching"),
    [(25, {"a", "b", "c"}), (22, {"a"}), (50, set())],
)
def test_age_boundaries(age, matching):
    cat = catalog_of(
        trip(
            1,
            [
                dep("a", ageBand="18-25"),
                dep("b", ageBand="25-35"),
                dep("c", ageBand="25-49"),
            ],
        )
    )
    assert set(dep_ids(run(cat, age=age))) == matching


def test_travelers_is_strict_on_seats_left():
    cat = catalog_of(
        trip(
            1, [dep("a", seatsLeft=2, salesStatus="ALMOST_FULL"), dep("b", seatsLeft=3)]
        )
    )
    assert dep_ids(run(cat, travelers=3)) == ["b"]
    assert run(cat, travelers=4).hits == ()


def test_duration_filters_on_trip_days():
    cat = catalog_of(
        trip(1, [dep("a", days=3)], numberOfDays=3),
        trip(2, [dep("b", days=8)], numberOfDays=8),
        trip(3, [dep("c", days=15)], numberOfDays=15),
    )
    assert hit_ids(run(cat, min_days=5, max_days=10)) == [2]
    assert hit_ids(run(cat, min_days=8)) == [2, 3]


def test_price_filters_departure_price_inclusive():
    cat = catalog_of(
        trip(
            1,
            [dep("a", priceEur=500), dep("b", priceEur=1000), dep("c", priceEur=1500)],
        )
    )
    assert dep_ids(run(cat, min_price=500, max_price=1000)) == ["a", "b"]


def test_destination_or_and_continent():
    cat = catalog_of(
        trip(1, [dep("a")], destination="Italy", continent="Europe"),
        trip(2, [dep("b")], destination="Japan", continent="Asia"),
        trip(3, [dep("c")], destination="Egypt", continent="Africa"),
    )
    assert hit_ids(run(cat, destinations=["Italy", "Japan"])) == [1, 2]
    assert hit_ids(run(cat, continents=["Africa"])) == [3]
    assert run(cat, destinations=["Italy"], continents=["Asia"]).hits == ()


def test_travel_types_or_within_list():
    cat = catalog_of(
        trip(1, [dep("a")], travelTypes=["Trekking & Hiking"]),
        trip(2, [dep("b")], travelTypes=["Safari", "Active"]),
        trip(3, [dep("c")], travelTypes=["City Escape"]),
    )
    assert hit_ids(run(cat, travel_types=["Active", "Trekking & Hiking"])) == [1, 2]


def test_max_physical_is_an_upper_bound():
    cat = catalog_of(
        trip(1, [dep("a")], physicalRating="LOW"),
        trip(2, [dep("b")], physicalRating="MEDIUM"),
        trip(3, [dep("c")], physicalRating="HIGH"),
    )
    assert hit_ids(run(cat, max_physical="MEDIUM")) == [1, 2]


def test_confirmed_only_and_private_room_apply_to_the_departure():
    cat = catalog_of(
        trip(
            1,
            [
                dep("a", isConfirmed=False, privateRoomBookable=True),
                dep("b", isConfirmed=True, privateRoomBookable=False),
            ],
        )
    )
    assert dep_ids(run(cat, confirmed_only=True)) == ["b"]
    assert dep_ids(run(cat, private_room=True)) == ["a"]
    assert run(cat, confirmed_only=True, private_room=True).hits == ()


def test_same_date_departures_both_appear_by_id():
    cat = catalog_of(
        trip(1, [dep("x-2", ageBand="25-49"), dep("x-1", ageBand="18-25")])
    )
    assert dep_ids(run(cat)) == ["x-1", "x-2"]


def test_default_order_is_earliest_departure_then_trip_id():
    cat = catalog_of(
        trip(3, [dep("c", start="2026-11-01")]),
        trip(2, [dep("b", start="2026-11-01")]),
        trip(1, [dep("a1", start="2026-12-01"), dep("a2", start="2026-11-20")]),
    )
    result = run(cat)
    assert hit_ids(result) == [2, 3, 1]
    assert [d.id for d in result.hits[2].departures] == ["a2", "a1"]


def test_totals_are_before_limit_and_hits_are_cut() -> None:
    cat = catalog_of(
        *(
            trip(i, [dep(f"d{i}"), dep(f"e{i}", start="2026-11-20")])
            for i in range(1, 6)
        )
    )
    result = search(SearchState(), cat, TODAY, limit=2)
    assert result.total_trips == 5
    assert result.total_departures == 10
    assert hit_ids(result) == [1, 2]


def test_total_departures_counts_only_departures_matching_every_filter() -> None:
    cat = catalog_of(
        trip(1, [dep("cheap", priceEur=500), dep("dear", priceEur=900)]),
        trip(
            2,
            [
                dep("sold", priceEur=500, salesStatus="SOLD_OUT"),
                dep("ok", priceEur=400),
            ],
        ),
    )
    result = run(cat, max_price=600)
    assert result.total_trips == 2
    assert result.total_departures == 2


def test_totals_are_zero_when_only_alternatives_are_found() -> None:
    cat = catalog_of(trip(1, [dep("a", start="2026-12-20")]))
    result = run(cat, **DEC)
    assert result.alternatives
    assert result.total_trips == 0
    assert result.total_departures == 0


def rated(value: float | None) -> dict:
    return {"rating": None if value is None else {"value": value, "count": 10}}


def sort_catalog() -> Catalog:
    return catalog_of(
        trip(
            1,
            [
                dep("1-late-cheap", start="2026-12-01", priceEur=500),
                dep("1-early-dear", start="2026-11-01", priceEur=900),
            ],
            **rated(4.0),
        ),
        trip(2, [dep("2a", start="2026-11-05", priceEur=700)], **rated(4.8)),
        trip(3, [dep("3a", start="2026-11-05", priceEur=700)], **rated(4.8)),
        trip(4, [dep("4a", start="2026-11-02", priceEur=300)], **rated(None)),
        trip(5, [dep("5a", start="2026-11-03", priceEur=500)], **rated(3.0)),
    )


def test_sort_price_orders_by_cheapest_departure_with_ties_by_start_then_id():
    result = run(sort_catalog(), sort="price")
    assert hit_ids(result) == [
        4,
        1,
        5,
        2,
        3,
    ]  # 1 and 5 tie at 500; 1's earliest start is earlier


def test_sort_date_orders_by_earliest_start_then_id():
    assert hit_ids(run(sort_catalog(), sort="date")) == [1, 4, 5, 2, 3]


def test_sort_rating_descending_unrated_last_ties_by_start_then_id():
    assert hit_ids(run(sort_catalog(), sort="rating")) == [2, 3, 1, 5, 4]


def test_rating_tie_goes_to_earliest_departure_before_id():
    cat = catalog_of(
        trip(1, [dep("a", start="2026-12-01")], **rated(4.0)),
        trip(2, [dep("b", start="2026-11-01")], **rated(4.0)),
    )
    assert hit_ids(run(cat, sort="rating")) == [2, 1]


def test_nested_departures_follow_sort_value():
    cat = sort_catalog()
    price_hit = next(h for h in run(cat, sort="price").hits if h.trip.id == 1)
    assert [d.id for d in price_hit.departures] == ["1-late-cheap", "1-early-dear"]
    for sort in ("date", "rating"):
        hit = next(h for h in run(cat, sort=sort).hits if h.trip.id == 1)
        assert [d.id for d in hit.departures] == ["1-early-dear", "1-late-cheap"]


def test_unset_sort_keeps_default_order():
    assert hit_ids(run(sort_catalog())) == [1, 4, 5, 2, 3]


def test_real_data_rating_sort_puts_unrated_trips_last():
    catalog = load_catalog(REAL_DATA)
    result = search(SearchState(sort="rating"), catalog, TODAY, limit=100)
    flags = [h.trip.rating is None for h in result.hits]
    assert flags == sorted(flags)
    assert sum(flags) == 5


def test_real_data_empty_state_returns_every_trip_with_a_bookable_departure():
    catalog = load_catalog(REAL_DATA)
    result = search(SearchState(), catalog, TODAY, limit=100)
    assert result.total_trips == 50
    assert len(result.hits) == 50


def test_real_data_continent_includes_trips_filled_from_the_map():
    catalog = load_catalog(REAL_DATA)
    raw = json.loads((REAL_DATA / "trips.json").read_text())["travels"]
    null_ids = {t["id"] for t in raw if t["continent"] is None}
    result = search(SearchState(continents=["Asia"]), catalog, TODAY, limit=100)
    asia_filled = {
        t.id for t in catalog.trips if t.id in null_ids and t.continent == "Asia"
    }
    assert asia_filled
    assert asia_filled <= {h.trip.id for h in result.hits}


def alt_dep_ids(alt) -> list[list[str]]:
    return [[d.id for d in h.departures] for h in alt.hits]


def alt_trip_ids(alt) -> list[int]:
    return [h.trip.id for h in alt.hits]


DEC = {"date_from": date(2026, 12, 1), "date_to": date(2026, 12, 10)}


def test_dates_alternative_ranks_by_distance_both_sides_nearest_departure_first():
    cat = catalog_of(
        trip(
            1,
            [
                dep("far-after", start="2027-01-20"),
                dep("near-before", start="2026-11-25"),  # 6 days before
            ],
        ),
        trip(2, [dep("after", start="2026-12-14")]),  # 4 days after the window
        trip(3, [dep("tie-early", start="2026-11-27")]),  # 4 days before
    )
    result = run(cat, **DEC)
    assert result.hits == ()
    alt = result.alternatives[0]
    assert alt.relaxed == "dates"
    assert alt_trip_ids(alt) == [3, 2, 1]  # tie at 4 days: earlier start first
    assert alt_dep_ids(alt)[2] == ["near-before", "far-after"]


@pytest.mark.parametrize(
    ("state", "relaxed"),
    [
        ({"max_price": 500}, "budget"),
        ({"min_days": 20}, "duration"),
        ({"text": "zzz"}, "text"),
        ({"travel_types": ["Safari"]}, "travel_types"),
        ({"continents": ["Asia"]}, "continent"),
    ],
)
def test_every_filter_is_relaxed_when_it_alone_blocks_the_search(state, relaxed):
    cat = catalog_of(
        trip(1, [dep("a", priceEur=900)]),
        trip(2, [], travelTypes=["Safari"], continent="Asia"),
    )
    [alt] = run(cat, **state).alternatives
    assert alt.relaxed == relaxed
    assert alt_trip_ids(alt) == [1]


COOKING_ITALY_DEC = {
    "text": "cooking",
    "destinations": ["Italy"],
    "max_price": 500,
    **DEC,
}


def test_closest_trips_miss_the_fewest_filters_and_say_which():
    cat = catalog_of(
        # misses dates, budget and text
        trip(1, [dep("a", start="2026-12-20", priceEur=900)]),
        # misses dates and budget
        trip(2, [dep("b", start="2027-03-20", priceEur=900)], title="Cooking"),
    )
    result = run(cat, **COOKING_ITALY_DEC)

    assert result.alternatives == () and result.no_results is None
    assert [c.hit.trip.id for c in result.closest] == [2, 1]
    assert result.closest[0].missed == ("dates", "budget")
    assert result.closest[0].label == "Doesn't match: dates, budget"
    assert result.closest[1].missed == ("dates", "budget", "text")


def test_closest_trips_prefer_the_asked_place_then_the_nearest_dates():
    state = {"destinations": ["Italy"], "max_price": 500, **DEC}
    cat = catalog_of(
        trip(
            1,
            [dep("a", start="2026-12-12", priceEur=400)],
            destination="Spain",
        ),
        trip(2, [dep("b", start="2027-02-01", priceEur=900)]),
        trip(3, [dep("c", start="2026-12-20", priceEur=900)]),
    )
    result = run(cat, **state)
    assert [c.hit.trip.id for c in result.closest] == [3, 2, 1]


def test_closest_trips_show_only_the_departures_that_miss_the_same_filters():
    cat = catalog_of(
        trip(
            1,
            [
                dep("two", start="2026-12-20", priceEur=400),
                dep("three", start="2026-12-20", priceEur=900),
                dep("two-far", start="2027-01-20", priceEur=400),
            ],
            destination="Spain",
        ),
        trip(2, []),
    )
    [close] = run(cat, destinations=["Italy"], max_price=500, **DEC).closest
    assert close.missed == ("dates", "destination")
    assert [d.id for d in close.hit.departures] == ["two", "two-far"]


def test_closest_trips_are_at_most_three_and_never_relax_the_hard_filters():
    cat = catalog_of(
        trip(1, [dep("sold", salesStatus="SOLD_OUT")]),
        trip(2, [dep("past", start="2026-10-01")]),
        trip(3, [dep("small", seatsLeft=2)]),
        trip(4, [dep("old", ageBand="45-55")]),
        trip(5, [dep("hard")], physicalRating="HIGH"),
        *(trip(i, [dep(f"ok{i}")]) for i in range(6, 11)),
    )
    result = run(
        cat, travelers=4, age=30, max_physical="LOW", max_price=500, text="zzz", **DEC
    )
    assert [c.hit.trip.id for c in result.closest] == [6, 7, 8]


def test_no_closest_trips_when_there_are_results_or_alternatives():
    cat = catalog_of(trip(1, [dep("a")]))
    assert run(cat).closest == ()
    result = run(cat, max_price=500)
    assert result.alternatives and result.closest == ()


def test_a_group_too_big_for_the_match_still_gets_trips_with_enough_seats():
    cat = catalog_of(
        trip(1, [dep("a", start="2026-12-02", seatsLeft=2), dep("b", seatsLeft=6)])
    )
    result = run(cat, travelers=4, **DEC)
    assert result.no_results.blocked_by == "travelers"
    assert result.no_results.max_seats == 2
    assert alt_dep_ids(result.alternatives[0]) == [["b"]]


def test_each_alternative_drops_exactly_one_constraint():
    cat = catalog_of(
        trip(1, [dep("a", start="2026-12-20", priceEur=400)]),
        trip(2, [dep("b", start="2026-12-20", priceEur=900)]),
        trip(3, [dep("c", start="2026-12-05", priceEur=900)]),
        trip(4, [dep("d", start="2026-12-05", priceEur=400)], destination="Spain"),
    )
    result = run(cat, max_price=500, destinations=["Italy"], **DEC)
    dates, budget = result.alternatives
    assert alt_dep_ids(dates) == [["a"]]  # price and destination kept
    assert alt_dep_ids(budget) == [["c"]]  # dates and destination kept


def test_alternatives_never_show_hidden_past_or_oversized_departures():
    cat = catalog_of(
        trip(
            1,
            [
                dep("sold", start="2026-12-12", salesStatus="SOLD_OUT"),
                dep("past", start="2026-10-01"),
                dep("small", start="2026-12-13", seatsLeft=2),
                dep("ok", start="2026-12-30"),
            ],
        )
    )
    alt = run(cat, travelers=4, **DEC).alternatives[0]
    assert alt_dep_ids(alt) == [["ok"]]


def test_at_most_two_alternatives_three_hits_each():
    cat = catalog_of(
        *(trip(i, [dep(f"x{i}", start="2026-12-20")]) for i in range(1, 6)),
        *(
            trip(i, [dep(f"y{i}", start="2026-12-05")], destination="Spain")
            for i in range(6, 11)
        ),
    )
    result = run(cat, destinations=["Italy"], **DEC)
    assert [a.relaxed for a in result.alternatives] == ["dates", "destination"]
    assert all(len(a.hits) == 3 for a in result.alternatives)


def test_no_alternatives_when_strict_search_has_results():
    cat = catalog_of(trip(1, [dep("a", priceEur=100)]))
    assert run(cat, max_price=500).alternatives == ()


def test_labels_with_and_without_kept_constraints():
    cat = catalog_of(
        trip(1, [dep("x", start="2026-12-20", priceEur=400)]),
        trip(2, [dep("z", start="2026-12-06", priceEur=400)], destination="Spain"),
    )
    result = run(cat, max_price=500, destinations=["Italy"], **DEC)
    assert [a.label for a in result.alternatives] == [
        "Keep under €500, Italy, change dates",
        "Keep 2026-12-01 to 2026-12-10, under €500, change destination",
    ]
    assert result.alternatives[0].kept == ("budget", "destination")
    cat2 = catalog_of(trip(1, [dep("a", start="2026-12-20")]))
    assert run(cat2, **DEC).alternatives[0].label == "Change dates"
    cat3 = catalog_of(
        trip(1, [], destination="Italy"), trip(2, [dep("a")], destination="Spain")
    )
    assert run(cat3, destinations=["Italy"]).alternatives[0].label == (
        "Change destination"
    )


def test_text_still_applies_inside_a_dates_alternative():
    cat = catalog_of(
        trip(1, [dep("a", start="2026-12-20")], description="A cooking lesson"),
        trip(2, [dep("b", start="2026-12-12")], description="Hiking only"),
    )
    alt = run(cat, text="cooking", **DEC).alternatives[0]
    assert alt.relaxed == "dates"
    assert alt_trip_ids(alt) == [1]


def test_sort_does_not_change_alternatives_with_own_ranking():
    cat = catalog_of(
        trip(1, [dep("a", start="2026-12-12", priceEur=2000)]),
        trip(2, [dep("b", start="2026-12-14", priceEur=100)]),
    )
    plain = run(cat, **DEC)
    sorted_ = run(cat, sort="price", **DEC)
    assert alt_trip_ids(plain.alternatives[0]) == [1, 2]
    assert plain.alternatives == sorted_.alternatives


def test_destination_alternative_keeps_continent_of_dropped_destinations():
    cat = catalog_of(
        trip(1, [dep("a", priceEur=2000)], destination="Italy"),
        trip(2, [dep("b")], destination="Spain"),
        trip(3, [dep("c")], destination="Peru", continent="America"),
    )
    result = run(cat, destinations=["Italy"], max_price=1500)
    # budget alt runs first; destination alt is second
    dest = next(a for a in result.alternatives if a.relaxed == "destination")
    assert alt_trip_ids(dest) == [2]  # Spain (Europe, price ok); Peru excluded


def test_destination_relaxation_skipped_when_continent_filter_contradicts():
    cat = catalog_of(trip(1, [dep("a")]), trip(2, [], continent="Asia"))
    result = run(cat, destinations=["Italy"], continents=["Asia"])
    assert [a.relaxed for a in result.alternatives] == ["continent"]


def test_non_distance_alternatives_use_sort_then_default_order():
    cat = catalog_of(
        trip(1, [dep("a", start="2026-11-10", priceEur=900)], destination="Spain"),
        trip(2, [dep("b", start="2026-11-20", priceEur=100)], destination="Spain"),
        trip(3, [], destination="Italy"),
    )
    italy = {"destinations": ["Italy"]}
    assert alt_trip_ids(run(cat, **italy).alternatives[0]) == [1, 2]
    assert alt_trip_ids(run(cat, sort="price", **italy).alternatives[0]) == [2, 1]


def two_departure_trip(id_: int, y_start: str, x_price: int = 900, **kw) -> dict:
    """x fits the dates but not the budget; y fits the budget but not the dates."""
    return trip(
        id_,
        [
            dep(f"x{id_}", start="2026-12-03", priceEur=x_price),
            dep(f"y{id_}", start=y_start, priceEur=400),
        ],
        **kw,
    )


def test_dedup_identical_sets_yield_one_alternative_and_next_candidate_fills():
    cat = catalog_of(
        two_departure_trip(1, "2026-12-12"),
        trip(2, [dep("z", start="2026-12-04", priceEur=400)], destination="Spain"),
    )
    result = run(cat, max_price=500, destinations=["Italy"], **DEC)
    # dates -> {1}, budget -> {1} (skipped), destination -> {2}
    assert [a.relaxed for a in result.alternatives] == ["dates", "destination"]
    assert [alt_trip_ids(a) for a in result.alternatives] == [[1], [2]]


def test_dedup_same_set_in_different_order_is_skipped():
    cat = catalog_of(
        two_departure_trip(1, "2026-12-12", x_price=900),  # dates 2, budget 400
        two_departure_trip(2, "2026-12-15", x_price=600),  # dates 5, budget 100
    )
    result = run(cat, max_price=500, **DEC)
    assert [a.relaxed for a in result.alternatives] == ["dates"]
    assert alt_trip_ids(result.alternatives[0]) == [1, 2]


def test_candidate_without_results_does_not_count():
    cat = catalog_of(
        trip(1, [dep("a", start="2026-12-20")], travelTypes=["Beach Life"]),
        trip(2, [], travelTypes=["Trekking & Hiking"]),
    )
    result = run(cat, text="zzz", travel_types=["Beach Life"], **DEC)
    # dates drop: text still unmet -> none; text drop: dates unmet -> none
    assert result.alternatives == ()
    result = run(cat, travel_types=["Trekking & Hiking"], **DEC)
    assert result.alternatives == ()


def test_travelers_cause_returns_blocked_by_with_max_seats_and_no_alternatives():
    cat = catalog_of(
        trip(1, [dep("a", seatsLeft=3)]),
        trip(2, [dep("b", seatsLeft=6), dep("c", seatsLeft=2)]),
    )
    result = run(cat, travelers=8)
    assert result.hits == ()
    assert result.alternatives == ()
    assert result.no_results.blocked_by == "travelers"
    assert result.no_results.max_seats == 6


def test_travelers_check_ignores_departures_failing_other_filters():
    cat = catalog_of(
        trip(1, [dep("a", seatsLeft=3)], destination="Peru"),
        trip(2, [dep("b", seatsLeft=9, salesStatus="SOLD_OUT")]),
    )
    result = run(cat, travelers=5, destinations=["Italy"])
    assert result.no_results.blocked_by != "travelers"


def test_candidates_run_with_travelers_kept_when_not_the_cause():
    cat = catalog_of(
        trip(1, [dep("a", start="2026-12-20", seatsLeft=2)]),
        trip(2, [dep("b", start="2026-12-20", seatsLeft=8)]),
    )
    result = run(cat, travelers=5, **DEC)
    assert result.no_results is None
    assert alt_trip_ids(result.alternatives[0]) == [2]


def test_nothing_found_suggests_every_set_constraint_in_order():
    cat = catalog_of(trip(1, [dep("a", salesStatus="SOLD_OUT")]))
    result = run(
        cat,
        text="zzz",
        max_physical="LOW",
        age=30,
        confirmed_only=True,
        private_room=True,
        max_price=500,
        destinations=["Italy"],
        **DEC,
    )
    assert result.hits == () and result.alternatives == ()
    assert result.no_results.blocked_by is None
    assert result.no_results.suggest_remove == (
        "dates",
        "budget",
        "text",
        "destination",
        "age",
        "max_physical",
        "confirmed_only",
        "private_room",
    )


def test_no_results_is_none_when_strict_search_has_results():
    cat = catalog_of(trip(1, [dep("a")]))
    assert run(cat).no_results is None


def test_no_results_is_none_when_alternatives_exist():
    cat = catalog_of(trip(1, [dep("a", start="2026-12-20")]))
    result = run(cat, **DEC)
    assert result.alternatives and result.no_results is None


def test_text_matches_word_prefix_not_substring():
    cat = catalog_of(
        trip(1, [dep("a")], description="A cooking lesson"),
        trip(2, [dep("b")], description="Check Facebook for photos"),
    )
    assert hit_ids(run(cat, text="cook")) == [1]


def test_text_matches_inflections_not_other_words():
    cat = catalog_of(
        trip(1, [dep("a")], description="Cooking classes"),
        trip(2, [dep("b")], description="A classic tour"),
    )
    assert hit_ids(run(cat, text="class")) == [1]
    assert hit_ids(run(cat, text="cook")) == [1]


def test_weak_single_term_match_is_not_a_text_match():
    cat = catalog_of(
        trip(1, [dep("a")], description="Cooking lesson"),
        trip(2, [dep("b")], description="Let us show you around"),
    )
    # 4 terms: a description-only hit on one term is a quarter, under the minimum.
    state = {"text": "cooking class", "text_synonyms": ["cooking", "cook", "show"]}
    assert hit_ids(run(cat, **state)) == [1]
    # A single-term query is not diluted: the same weak-field hit still counts.
    assert hit_ids(run(cat, text="show")) == [2]


def test_text_ignores_case_and_accents():
    cat = catalog_of(trip(1, [dep("a")], title="Café de Paris"))
    assert hit_ids(run(cat, text="CAFE")) == [1]


def test_synonyms_match_like_phrase_terms():
    cat = catalog_of(
        trip(1, [dep("a")], description="A cooking lesson"),
        trip(2, [dep("b")]),
    )
    assert hit_ids(run(cat, text="class", text_synonyms=["Cooking"])) == [1]


@pytest.mark.parametrize("field", ["title", "shortDescription", "description"])
def test_text_matches_each_descriptive_field(field):
    cat = catalog_of(trip(1, [dep("a")]), trip(2, [dep("b")], **{field: "Tango"}))
    assert hit_ids(run(cat, text="tango")) == [2]


def test_text_matches_highlights_but_not_day_titles():
    in_highlights = [{"day": 1, "title": "Arrival", "highlights": ["Tango night"]}]
    in_day_title = [{"day": 1, "title": "Tango night", "highlights": []}]
    cat = catalog_of(
        trip(1, [dep("a")], itinerary=in_highlights),
        trip(2, [dep("b")], itinerary=in_day_title),
    )
    assert hit_ids(run(cat, text="tango")) == [1]


def test_title_match_outranks_highlights_only_match():
    cat = catalog_of(
        trip(
            1,
            [dep("a", start="2026-11-01")],
            itinerary=[{"day": 1, "title": "x", "highlights": ["Cooking class"]}],
        ),
        trip(2, [dep("b", start="2026-12-01")], title="Cooking class in Bali"),
    )
    assert hit_ids(run(cat, text="cooking")) == [2, 1]


def test_text_score_is_sum_of_weights_of_fields_hit():
    cat = catalog_of(trip(1, [dep("a")], title="Tango Paris", description="tango"))
    # title: 3 ; description: 1 ; unmatched synonyms do not dilute it
    [hit] = run(cat, text="tango milonga").hits
    assert hit.score == pytest.approx(4.0)


def test_many_synonyms_do_not_dilute_a_title_hit():
    cat = catalog_of(trip(1, [dep("a")], title="Snorkeling in the Galapagos"))
    state = {
        "text": "underwater",
        "text_synonyms": ["snorkeling", "diving", "scuba", "coral reef", "fish"],
    }
    assert hit_ids(run(cat, **state)) == [1]


def test_one_highlight_hit_is_a_match_among_many_synonyms():
    cat = catalog_of(
        trip(
            1,
            [dep("a")],
            itinerary=[{"day": 1, "title": "x", "highlights": ["Boat cruise"]}],
        )
    )
    state = {"text": "ship", "text_synonyms": ["cruise", "sailing", "catamaran"]}
    assert hit_ids(run(cat, **state)) == [1]


def test_one_description_only_hit_among_many_terms_is_not_a_match():
    cat = catalog_of(trip(1, [dep("a")], description="Let us show you around"))
    state = {"text": "cooking class", "text_synonyms": ["cook", "show"]}
    assert hit_ids(run(cat, **state)) == []


def test_half_the_terms_in_the_description_are_a_match():
    cat = catalog_of(trip(1, [dep("a")], description="Cooking in a pottery workshop"))
    state = {"text": "cooking", "text_synonyms": ["pottery", "weaving", "painting"]}
    assert hit_ids(run(cat, **state)) == [1]


def test_moods_never_filter_but_meeting_minimum_ranks_higher():
    cat = catalog_of(
        trip(1, [dep("a", start="2026-11-01")], moods={"party": 10}),
        trip(2, [dep("b", start="2026-12-01")], moods={"party": 40}),
    )
    result = run(cat, moods={"party": 40})
    assert hit_ids(result) == [2, 1]
    assert [h.score for h in result.hits] == pytest.approx([1.0, 0.25])


def test_mood_fit_is_averaged_over_requested_moods():
    cat = catalog_of(trip(1, [dep("a")], moods={"party": 40, "relax": 0}))
    [hit] = run(cat, moods={"party": 40, "relax": 40}).hits
    assert hit.score == pytest.approx(0.5)


def test_match_score_is_text_plus_mood_fit():
    cat = catalog_of(trip(1, [dep("a")], title="Tango", moods={"party": 40}))
    [hit] = run(cat, text="tango", moods={"party": 40}).hits
    assert hit.score == pytest.approx(4.0)


def test_no_text_no_moods_scores_zero_and_orders_by_date_then_id():
    cat = catalog_of(
        trip(2, [dep("b", start="2026-11-01")]),
        trip(1, [dep("a", start="2026-11-01")]),
        trip(3, [dep("c", start="2026-10-20")]),
    )
    result = run(cat)
    assert hit_ids(result) == [3, 1, 2]
    assert {h.score for h in result.hits} == {0.0}


def test_real_data_cooking_class_ranks_bali_before_costa_rica():
    cat = load_catalog(REAL_DATA)
    result = search(
        SearchState(text="cooking class", text_synonyms=["cooking", "cook", "show"]),
        cat,
        TODAY,
        limit=50,
    )
    titles = [h.trip.title for h in result.hits]
    bali = next(i for i, t in enumerate(titles) if t.startswith("Bali"))
    costa_rica = next(i for i, t in enumerate(titles) if t.startswith("Costa Rica"))
    assert bali < costa_rica


def _latin_america_catalog() -> Catalog:
    return catalog_of(
        trip(1, [dep("a")], destination="Peru", continent="America"),
        trip(2, [dep("b")], destination="Argentina", continent="America"),
        trip(3, [dep("c")], destination="Canada", continent="America"),
        trip(4, [dep("d")], destination="Spain"),
    )


def test_a_place_with_no_trips_offers_its_region_as_a_destination_alternative():
    result = run(_latin_america_catalog(), destinations=["Brazil"])

    assert result.hits == ()
    [alt] = result.alternatives
    assert alt.relaxed == "destination"
    assert alt_trip_ids(alt) == [1, 2]  # Latin America only: not Canada, not Spain


def test_a_place_with_no_trips_keeps_the_other_filters_in_its_alternative():
    cat = catalog_of(
        trip(1, [dep("a", priceEur=500)], destination="Peru", continent="America"),
        trip(
            2, [dep("b", priceEur=3000)], destination="Argentina", continent="America"
        ),
    )
    result = run(cat, destinations=["Brazil"], max_price=1000)

    [alt] = result.alternatives
    assert alt_trip_ids(alt) == [1]


def test_a_place_with_no_trips_next_to_an_offered_one_searches_the_offered_one():
    result = run(_latin_america_catalog(), destinations=["Peru", "Brazil"])

    assert hit_ids(result) == [1]
    assert result.alternatives == ()


def test_an_offered_destination_with_no_same_continent_trip_keeps_the_dead_end():
    result = run(catalog_of(trip(1, [])), destinations=["Italy"])

    assert result.alternatives == ()
