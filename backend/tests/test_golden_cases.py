"""No-LLM check of the golden set `evals/cases.json` on the real data.

Every expected state must validate against the catalog, and searching it with
Demo today must return exactly the expected trip IDs and Alternative labels.
The expectations are literals reviewed against the data, not recomputed here.
"""

from datetime import date

import pytest

from catalog import load_catalog
from config import REPO_ROOT
from evals.cases import load_cases
from search import search

TODAY = date(2026, 10, 16)
CASES = load_cases()
TURNS = [
    pytest.param(case, i, turn, id=f"{case.id}[{i}]")
    for case in CASES
    for i, turn in enumerate(case.turns)
]


@pytest.fixture(scope="module")
def catalog():
    return load_catalog(REPO_ROOT / "data")


def test_case_ids_are_unique():
    ids = [case.id for case in CASES]
    assert len(ids) == len(set(ids))


def test_every_case_has_turns():
    assert all(case.turns for case in CASES)


def test_faq_turns_keep_the_page_state():
    for case in CASES:
        if case.category == "faq":
            assert all(t.expected_state == case.page_state for t in case.turns)


@pytest.mark.parametrize(("case", "index", "turn"), TURNS)
def test_turn_expectations_match_search(catalog, case, index, turn):
    case.page_state.check_against(catalog)
    turn.expected_state.check_against(catalog)
    for trip_id in turn.expected_trip_ids:
        assert catalog.get_trip(trip_id) is not None, trip_id

    result = search(turn.expected_state, catalog, TODAY)

    assert [h.trip.id for h in result.hits] == turn.expected_trip_ids
    assert [a.label for a in result.alternatives] == turn.expected_labels
