"""The map of places with no trips (ADR-0020)."""

from catalog import load_catalog
from catalog.continents import (
    CONTINENT_BY_DESTINATION,
    DESTINATIONS_BY_REGION,
    NEARBY_BY_UNOFFERED_PLACE,
    nearby_destinations,
)
from config import REPO_ROOT


def test_every_place_points_to_a_region_or_a_continent_with_destinations():
    for place, area in NEARBY_BY_UNOFFERED_PLACE.items():
        assert nearby_destinations([place]), (place, area)
        assert area in DESTINATIONS_BY_REGION or area in set(
            CONTINENT_BY_DESTINATION.values()
        ), (place, area)


def test_no_place_is_also_a_destination_with_trips():
    offered = {t.destination for t in load_catalog(REPO_ROOT / "data").trips}
    assert offered.isdisjoint(NEARBY_BY_UNOFFERED_PLACE)


def test_brazil_is_near_latin_america_and_germany_near_europe():
    assert nearby_destinations(["Brazil"]) == sorted(
        DESTINATIONS_BY_REGION["Latin America"]
    )
    assert "Spain" in nearby_destinations(["Germany"])
    assert "Peru" not in nearby_destinations(["Germany"])


def test_unknown_names_and_offered_ones_have_no_nearby_destinations():
    assert nearby_destinations(["Atlantis", "Japan"]) == []
