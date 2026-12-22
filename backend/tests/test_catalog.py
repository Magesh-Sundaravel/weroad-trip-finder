import json
from pathlib import Path

import pytest

from catalog import CatalogError, get_catalog, load_catalog
from catalog.continents import DESTINATIONS_BY_REGION
from catalog.models import PhysicalRating, SalesStatus
from config import REPO_ROOT, get_settings

REAL_DATA = REPO_ROOT / "data"


def _departure(id_: str = "1-1", **overrides: object) -> dict:
    base = {
        "id": id_,
        "startingDate": "2026-10-21",
        "endingDate": "2026-10-25",
        "priceEur": 669,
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


def _trip(
    id_: int = 1, departures: list[dict] | None = None, **overrides: object
) -> dict:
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
        "itinerary": [
            {"day": 1, "title": "Welcome", "nights": "Naples", "highlights": ["x"]}
        ],
        "tours": [_departure()] if departures is None else departures,
    }
    return base | overrides


def _write(
    tmp_path: Path,
    trips: list[dict],
    faqs: list[dict] | None = None,
    notes: object = None,
) -> Path:
    (tmp_path / "trips.json").write_text(json.dumps({"notes": notes, "travels": trips}))
    (tmp_path / "faqs.json").write_text(json.dumps({"faqs": faqs or []}))
    return tmp_path


def test_real_data_loads_expected_counts() -> None:
    catalog = load_catalog(REAL_DATA)

    assert len(catalog.trips) == 50
    assert sum(len(t.departures) for t in catalog.trips) == 500
    assert len(catalog.faqs) == 50


def test_real_data_files_are_untouched() -> None:
    before = {p: p.read_bytes() for p in REAL_DATA.glob("*.json")}
    load_catalog(REAL_DATA)
    assert {p: p.read_bytes() for p in REAL_DATA.glob("*.json")} == before


def test_notes_travels_string_is_ignored(tmp_path: Path) -> None:
    catalog = load_catalog(_write(tmp_path, [_trip()], notes={"travels": "a string"}))
    assert [t.id for t in catalog.trips] == [1]


def test_maps_json_shape_to_models(tmp_path: Path) -> None:
    faq = {
        "id": 1,
        "scope": "destination",
        "destination": "Italy",
        "title": "t",
        "body": "b",
        "url": "u",
    }
    catalog = load_catalog(_write(tmp_path, [_trip(rating=None)], [faq]))

    trip = catalog.trips[0]
    dep = trip.departures[0]
    assert trip.number_of_days == 5
    assert trip.physical_rating is PhysicalRating.LOW
    assert trip.rating is None
    assert trip.short_description is None
    assert dep.sales_status is SalesStatus.CONFIRMED
    assert dep.start_date.isoformat() == "2026-10-21"
    assert dep.price_eur == 669
    assert dep.base_price_eur is None
    assert catalog.faqs[0].destination == "Italy"


def _raw_real_trips() -> list[dict]:
    return json.loads((REAL_DATA / "trips.json").read_text())["travels"]


def test_real_data_every_trip_has_a_continent() -> None:
    catalog = load_catalog(REAL_DATA)

    assert all(t.continent for t in catalog.trips)
    assert {t.destination for t in catalog.trips} >= {"Thailand", "Egypt"}
    by_dest = {t.destination: t.continent for t in catalog.trips}
    assert by_dest["Thailand"] == "Asia"
    assert by_dest["Egypt"] == "Africa"
    assert by_dest["Turkey"] == "Europe"
    assert by_dest["Dominican Republic"] == "America"


def test_real_data_null_continents_are_filled_and_existing_kept() -> None:
    raw = {t["id"]: t["continent"] for t in _raw_real_trips()}
    catalog = load_catalog(REAL_DATA)

    assert sum(c is None for c in raw.values()) == 15
    for trip in catalog.trips:
        if raw[trip.id] is not None:
            assert trip.continent == raw[trip.id]


def test_map_agrees_with_every_continent_in_the_file(tmp_path: Path) -> None:
    trips = _raw_real_trips()
    expected = {t["id"]: t["continent"] for t in trips if t["continent"]}
    assert len(expected) == 35
    stripped = [t | {"continent": None} for t in trips]

    catalog = load_catalog(_write(tmp_path, stripped))

    assert {t.id: t.continent for t in catalog.trips if t.id in expected} == expected


def test_continent_in_file_is_not_overridden(tmp_path: Path) -> None:
    catalog = load_catalog(_write(tmp_path, [_trip(continent="Asia")]))
    assert catalog.trips[0].continent == "Asia"


def test_latin_america_alias_is_the_catalogs_latin_american_destinations() -> None:
    catalog = load_catalog(REAL_DATA)
    continent = {t.destination: t.continent for t in catalog.trips}
    latin_america = [
        "Argentina",
        "Colombia",
        "Costa Rica",
        "Dominican Republic",
        "Ecuador",
        "Guatemala",
        "Mexico",
        "Peru",
        "Puerto Rico",
    ]

    assert DESTINATIONS_BY_REGION["Latin America"] == latin_america
    assert all(continent[d] == "America" for d in latin_america)


def test_null_continent_is_filled_from_destination(tmp_path: Path) -> None:
    catalog = load_catalog(
        _write(tmp_path, [_trip(destination="Thailand", continent=None)])
    )
    assert catalog.trips[0].continent == "Asia"


def test_unmapped_destination_raises_catalog_error(tmp_path: Path) -> None:
    data = _write(tmp_path, [_trip(destination="Atlantis", continent=None)])
    with pytest.raises(CatalogError, match="Atlantis"):
        load_catalog(data)


def test_unmapped_destination_raises_even_with_continent_in_file(
    tmp_path: Path,
) -> None:
    data = _write(tmp_path, [_trip(destination="Atlantis", continent="Europe")])
    with pytest.raises(CatalogError, match="Atlantis"):
        load_catalog(data)


def test_lookups_by_trip_id_and_departure_id(tmp_path: Path) -> None:
    same_day = [_departure("1-1"), _departure("1-2")]
    catalog = load_catalog(
        _write(tmp_path, [_trip(1, same_day), _trip(2, [_departure("2-1")])])
    )

    trip = catalog.get_trip(2)
    departure = catalog.get_departure("1-2")
    assert trip is not None and trip.id == 2
    assert catalog.get_departure("1-1") is not catalog.get_departure("1-2")
    assert departure is not None and departure.id == "1-2"


def test_unknown_lookup_returns_none(tmp_path: Path) -> None:
    catalog = load_catalog(_write(tmp_path, [_trip()]))
    assert catalog.get_trip(99) is None
    assert catalog.get_departure("nope") is None


def test_real_data_same_date_departures_stay_distinct() -> None:
    catalog = load_catalog(REAL_DATA)
    all_deps = [d for t in catalog.trips for d in t.departures]
    assert len({d.id for d in all_deps}) == 500
    for dep in all_deps:
        assert catalog.get_departure(dep.id) is dep


@pytest.mark.parametrize(
    ("trips", "offender"),
    [
        ([_trip(1, [_departure("1-1")]), _trip(2, [_departure("1-1")])], "1-1"),
        ([_trip(1, [_departure("1-1", endingDate="2026-10-30")])], "1-1"),
        ([_trip(1, [_departure("1-9", seatsLeft=-1)])], "1-9"),
    ],
    ids=["duplicate-id", "wrong-duration", "negative-seats"],
)
def test_corrupt_data_raises_catalog_error_naming_offender(
    tmp_path: Path, trips: list[dict], offender: str
) -> None:
    with pytest.raises(CatalogError, match=offender):
        load_catalog(_write(tmp_path, trips))


def test_missing_file_raises_catalog_error(tmp_path: Path) -> None:
    with pytest.raises(CatalogError):
        load_catalog(tmp_path)


def test_invalid_value_raises_catalog_error(tmp_path: Path) -> None:
    bad = _trip(1, [_departure("1-1", salesStatus="BOGUS")])
    with pytest.raises(CatalogError, match="BOGUS|salesStatus"):
        load_catalog(_write(tmp_path, [bad]))


def test_get_catalog_is_cached_and_uses_settings_data_dir(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DATA_DIR", str(REAL_DATA))
    get_settings.cache_clear()
    get_catalog.cache_clear()
    try:
        assert get_catalog() is get_catalog()
        assert len(get_catalog().trips) == 50
    finally:
        get_settings.cache_clear()
        get_catalog.cache_clear()
