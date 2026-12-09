from datetime import date

import pytest
from pydantic import ValidationError

from catalog import load_catalog
from config import REPO_ROOT
from search import SearchState, search

UNSET_SCALARS = (
    "text",
    "date_from",
    "date_to",
    "min_days",
    "max_days",
    "min_price",
    "max_price",
    "travelers",
    "age",
    "max_physical",
    "confirmed_only",
    "private_room",
    "sort",
)


def test_empty_state_is_valid_and_unconstrained():
    state = SearchState()
    assert state.date_mode == "fit"
    assert state.text_synonyms == []
    assert state.moods == {}
    assert state.destinations == []
    assert state.continents == []
    assert state.travel_types == []
    for name in UNSET_SCALARS:
        assert getattr(state, name) is None, name


@pytest.mark.parametrize(
    "kwargs",
    [
        {"date_from": date(2026, 10, 19)},
        {"date_to": date(2026, 10, 24)},
        {"date_from": date(2026, 10, 19), "date_to": date(2026, 10, 19)},
        {"min_days": 5, "max_days": 5},
        {"min_price": 500, "max_price": 500},
        {"min_days": 5},
        {"max_price": 900},
        {"travelers": 1},
        {"age": 25},
        {"date_mode": "start"},
        {"sort": "rating"},
        {"max_physical": "LOW"},
        {"destinations": ["Japan"], "continents": ["Asia"], "travel_types": ["Safari"]},
        {"moods": {"relax": 4, "culture": 3}},
    ],
)
def test_valid_states(kwargs):
    SearchState(**kwargs)


@pytest.mark.parametrize(
    "kwargs",
    [
        {"date_from": date(2026, 10, 25), "date_to": date(2026, 10, 24)},
        {"min_days": 6, "max_days": 5},
        {"min_price": 901, "max_price": 900},
        {"travelers": 0},
        {"date_mode": "approx"},
        {"sort": "popularity"},
        {"age": "25-35"},
    ],
)
def test_rejected_states(kwargs):
    with pytest.raises(ValidationError):
        SearchState(**kwargs)


UNKNOWN_VALUES = [
    ({"destinations": ["Atlantis"]}, "destination: Atlantis"),
    ({"destinations": ["Japan", "Atlantis"]}, "destination: Atlantis"),
    ({"continents": ["Antarctica"]}, "continent: Antarctica"),
    ({"travel_types": ["Skydiving"]}, "travel type: Skydiving"),
    ({"moods": {"romance": 3}}, "mood: romance"),
]


def test_construction_does_no_catalog_lookup(monkeypatch):
    def boom():
        raise AssertionError("get_catalog called")

    monkeypatch.setattr("catalog.get_catalog", boom)
    monkeypatch.setattr("search.state.get_catalog", boom, raising=False)
    SearchState(destinations=["Atlantis"])


@pytest.mark.parametrize(("kwargs", "message"), UNKNOWN_VALUES)
def test_check_against_rejects_unknown_values(kwargs, message):
    catalog = load_catalog(REPO_ROOT / "data")
    with pytest.raises(ValueError, match=message) as error:
        SearchState(**kwargs).check_against(catalog)
    assert "Valid:" in str(error.value)


@pytest.mark.parametrize(("kwargs", "message"), UNKNOWN_VALUES)
def test_search_rejects_unknown_values(kwargs, message):
    catalog = load_catalog(REPO_ROOT / "data")
    with pytest.raises(ValueError, match=message):
        search(SearchState(**kwargs), catalog, date(2026, 10, 16))


def test_check_against_accepts_known_values():
    catalog = load_catalog(REPO_ROOT / "data")
    SearchState(
        destinations=["Japan"], continents=["Asia"], travel_types=["Safari"]
    ).check_against(catalog)


def test_text_synonyms_not_shared_between_instances():
    a, b = SearchState(), SearchState()
    a.text_synonyms.append("cook")
    assert b.text_synonyms == []


def test_check_against_accepts_a_place_with_no_trips_but_not_a_made_up_one():
    catalog = load_catalog(REPO_ROOT / "data")
    SearchState(destinations=["Brazil", "Japan"]).check_against(catalog)
    with pytest.raises(ValueError, match="Atlantis"):
        SearchState(destinations=["Atlantis"]).check_against(catalog)
