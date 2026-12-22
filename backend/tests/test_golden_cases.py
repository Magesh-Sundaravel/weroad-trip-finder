"""No-LLM check of the golden set `evals/cases.json` on the real data.

Every expected state must validate against the catalog. Searching it with Demo
today must return the expected trip IDs (in order only for sort cases), every
`must_include` trip and no `must_not_include` trip, the expected Alternatives
(dropped and kept constraints, trips, and labels where given) and the expected
"nothing found" result. No departure search shows for any turn may break rule
1. Every turn cites its sources (`rule_refs`), every source must exist, and
every product rule, README requirement and data-profile Decision must be cited
by at least one case: the failure message prints the coverage matrix.
"""

import re
from collections import Counter, defaultdict
from datetime import date

import pytest

from catalog import SalesStatus, load_catalog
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
HIDDEN = {SalesStatus.SOLD_OUT, SalesStatus.NOT_AVAILABLE, SalesStatus.WAITING_LIST}

# What the golden set must cover. README and CLAUDE.md state the same 5 rules.
REQUIREMENTS = {
    "rule:1": "Only bookable departures are shown",
    "rule:2": "Zero results is never a dead end",
    "rule:3": "Start from the current search state",
    "rule:4": "Refinements accumulate",
    "rule:5": "Never invent trips, prices, dates or availability",
    "readme:start-from-current-search": "starts from the user's current search",
    "readme:refine-natural-language": "refine it in natural language over turns",
    "readme:bookable-even-when-zero": "bookable trips even when nothing matches",
    "readme:llm-updates-state": "each message becomes a SearchState change",
    **{f"D{n}": f"data-profile Decision {n}" for n in range(1, 11)},
}


@pytest.fixture(scope="module")
def catalog():
    return load_catalog(REPO_ROOT / "data")


def _ref_exists(ref: str) -> bool:
    kind, _, value = ref.partition(":")
    if ref in REQUIREMENTS:
        return True
    if re.fullmatch(r"ADR-\d{4}", ref):
        return any((REPO_ROOT / "docs" / "adr").glob(f"{ref[4:]}-*.md"))
    if kind == "glossary":
        glossary = (REPO_ROOT / "GLOSSARY.md").read_text("utf-8")
        return f"**{value}**:" in glossary
    if kind == "profile":
        profile = (REPO_ROOT / "docs" / "data-profile.md").read_text("utf-8")
        return f"\n## {value.removeprefix('§')}. " in profile
    return False


def test_case_ids_are_unique():
    ids = [case.id for case in CASES]
    assert [i for i, n in Counter(ids).items() if n > 1] == []


def test_golden_set_has_the_agreed_size_and_shape():
    multi_turn = [c.id for c in CASES if len(c.turns) >= 3]
    zero = [c.id for c in CASES if any(t.expected_trip_ids == [] for t in c.turns)]
    categories = Counter(c.category for c in CASES)

    assert 30 <= len(CASES) <= 45
    assert len(multi_turn) >= 8, multi_turn
    assert len(zero) >= 8, zero
    assert set(categories) == {
        "page-state",
        "interpretation",
        "accumulation",
        "bookability",
        "zero-results",
        "faq",
        "robustness",
    }
    assert sum("smoke" in c.tags for c in CASES) >= 3


@pytest.mark.parametrize(("case", "index", "turn"), TURNS)
def test_every_turn_cites_sources_that_exist(case, index, turn):
    assert turn.rule_refs, "cite the ADR, Decision or GLOSSARY entry behind it"
    assert [r for r in turn.rule_refs if not _ref_exists(r)] == []


def test_every_requirement_has_a_case():
    cited = defaultdict(set)
    for case in CASES:
        for turn in case.turns:
            for ref in turn.rule_refs:
                cited[ref].add(case.id)
    matrix = "\n".join(
        f"{req:34} {len(cited[req]):2}  {', '.join(sorted(cited[req]))}"
        for req in REQUIREMENTS
    )
    missing = [req for req in REQUIREMENTS if not cited[req]]
    assert not missing, f"no case covers {missing}\n{matrix}"


def _numbered_items(path: str, heading: str) -> list[int]:
    text = (REPO_ROOT / path).read_text("utf-8")
    section = text.split(f"\n{heading}\n", 1)[1].split("\n## ", 1)[0]
    return [int(n) for n in re.findall(r"^(\d+)\. \*\*", section, re.MULTILINE)]


def test_requirements_list_every_readme_rule_and_profile_decision():
    rules = _numbered_items("README.md", "## Product rules")
    decisions = _numbered_items("docs/data-profile.md", "## Decisions")

    assert rules == [1, 2, 3, 4, 5]
    assert {f"rule:{n}" for n in rules} <= set(REQUIREMENTS)
    assert {f"D{n}" for n in decisions} == {
        r for r in REQUIREMENTS if re.fullmatch(r"D\d+", r)
    }


def test_the_data_matches_the_profile_bookability_counts(catalog):
    deps = [d for t in catalog.trips for d in t.departures]

    assert sum(d.sales_status == SalesStatus.WAITING_LIST for d in deps) == 4
    assert sum(d.sales_status == SalesStatus.SOLD_OUT for d in deps) == 10
    assert (
        sum(
            d.sales_status == SalesStatus.NOT_AVAILABLE
            and d.seats_left > 0
            and d.start_date >= TODAY
            for d in deps
        )
        == 125
    )
    assert sum(d.start_date < TODAY for d in deps) == 5


@pytest.mark.parametrize(
    "case", [c for c in CASES if c.category == "bookability"], ids=lambda c: c.id
)
def test_trap_notes_name_a_departure_that_is_not_bookable_for_the_case(catalog, case):
    named = re.findall(r"departure (\d+-\d+)", case.notes)
    assert named, "a trap case names its target departure in its notes"

    for departure_id in named:
        d = catalog.get_departure(departure_id)
        assert (
            d.sales_status in HIDDEN
            or d.start_date < TODAY
            or any(
                t.expected_state.travelers and d.seats_left < t.expected_state.travelers
                for t in case.turns
            )
        ), departure_id


def test_zero_results_cases_end_in_alternatives_or_a_named_cause():
    for case in CASES:
        if case.category == "zero-results":
            last = case.turns[-1]
            assert last.expected_trip_ids == [], case.id
            assert (
                last.expected_alternatives
                or last.expected_closest_ids
                or last.expected_no_results
            ), case.id


def test_faq_turns_keep_the_page_state_and_expect_faqs():
    for case in CASES:
        if case.category == "faq":
            assert all(t.expected_state == case.page_state for t in case.turns)
            assert all(t.expected_faq_ids or t.expect_no_faq for t in case.turns)


def test_text_driven_turns_check_must_include_not_exact_trips():
    for case_id in ("text-snorkelling", "text-christmas-markets"):
        case = next(c for c in CASES if c.id == case_id)
        assert all(t.must_include and t.must_not_include for t in case.turns)


@pytest.mark.parametrize(("case", "index", "turn"), TURNS)
def test_turn_expectations_match_search(catalog, case, index, turn):
    case.page_state.check_against(catalog)
    turn.expected_state.check_against(catalog)
    named = turn.wanted_trip_ids + turn.must_not_include
    named += [i for a in turn.expected_alternatives for i in a.trip_ids]
    assert [i for i in named if catalog.get_trip(i) is None] == []
    faq_ids = {f.id for f in catalog.faqs}
    assert set(turn.expected_faq_ids) <= faq_ids

    result = search(turn.expected_state, catalog, TODAY)
    ids = [h.trip.id for h in result.hits]

    if turn.expected_trip_ids is not None:
        if turn.expected_state.sort is not None:
            assert ids == turn.expected_trip_ids
        else:
            assert sorted(ids) == sorted(turn.expected_trip_ids)
    assert set(turn.must_include) <= set(ids)
    if turn.scored_fields is None:
        assert not set(turn.must_not_include) & set(ids)
        got = [
            (a.relaxed, list(a.kept), [h.trip.id for h in a.hits])
            for a in result.alternatives
        ]
        want = [(a.relaxed, a.kept, a.trip_ids) for a in turn.expected_alternatives]
        assert got == want
        assert [c.hit.trip.id for c in result.closest] == turn.expected_closest_ids
        nr = result.no_results
        want_nr = turn.expected_no_results
        assert (nr is None) == (want_nr is None)
        if nr is not None:
            assert (nr.blocked_by, nr.max_seats, list(nr.suggest_remove)) == (
                want_nr.blocked_by,
                want_nr.max_seats,
                want_nr.suggest_remove,
            )
    if turn.expected_labels is not None:
        assert [a.label for a in result.alternatives] == turn.expected_labels


@pytest.mark.parametrize(("case", "index", "turn"), TURNS)
def test_no_turn_shows_a_departure_that_breaks_rule_1(catalog, case, index, turn):
    """A global Leak check on every turn's expected search, results and Alternatives."""
    result = search(turn.expected_state, catalog, TODAY)
    hits = list(result.hits) + [h for a in result.alternatives for h in a.hits]
    hits += [c.hit for c in result.closest]
    travelers = turn.expected_state.travelers or 1

    for hit in hits:
        for d in hit.departures:
            raw = catalog.get_departure(d.id)
            assert raw.sales_status not in HIDDEN, d.id
            assert raw.seats_left >= travelers, d.id
            assert raw.start_date >= TODAY, d.id


@pytest.mark.parametrize(("case", "index", "turn"), TURNS)
def test_results_are_one_card_per_trip_with_its_departures(catalog, case, index, turn):
    """Decision 7: one card per trip, its bookable departures nested under it."""
    result = search(turn.expected_state, catalog, TODAY)
    for hits in [result.hits, *(a.hits for a in result.alternatives)]:
        ids = [h.trip.id for h in hits]
        assert len(ids) == len(set(ids))
        assert all(h.departures for h in hits)


def test_tool_expectations_follow_the_prompt():
    """Details turns need a search first; FAQ turns call only `answer_faq`."""
    for case in CASES:
        for turn in case.turns:
            if turn.expected_faq_ids or turn.expect_no_faq:
                assert turn.wanted_tools == {"answer_faq"}, case.id
            if turn.expected_tools and "get_trip_details" in turn.expected_tools:
                assert "update_search_state" in turn.expected_tools, case.id
    details = [
        c.id
        for c in CASES
        for t in c.turns
        if t.expected_tools and "get_trip_details" in t.expected_tools
    ]
    assert len(details) >= 2
