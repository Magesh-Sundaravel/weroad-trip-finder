from datetime import date, timedelta

import pytest

from agent.trace import ToolCallTrace
from catalog import Catalog, Departure, SalesStatus, Trip, get_catalog
from evals.cases import Turn
from evals.scorers import (
    TurnScores,
    aggregate,
    alternatives_match,
    faq_match,
    leaks,
    score_turn,
    state_exact,
    state_field_accuracy,
    trip_order,
    trip_recall,
    trip_violations,
)
from search.response import AlternativeOut, SearchResponse
from search.results import Constraint
from search.state import SearchState


def _s(**fields: object) -> SearchState:
    return SearchState.model_validate(fields)


@pytest.mark.parametrize(
    ("expected", "actual", "score"),
    [
        ({}, {}, 1),
        ({"destinations": ["Japan", "Peru"]}, {"destinations": ["Peru", "Japan"]}, 1),
        ({"text": "Cooking Class"}, {"text": "class cooking"}, 1),
        ({"text": "cooking"}, {"text": "cooking", "text_synonyms": ["chef"]}, 1),
        ({"moods": {"relax": 3}}, {"moods": {"relax": 4}}, 0),
        ({"date_from": date(2026, 10, 19)}, {"date_from": date(2026, 10, 20)}, 0),
        ({}, {"date_mode": "start"}, 0),
        ({"max_price": 600}, {}, 0),
    ],
)
def test_state_exact(expected: dict, actual: dict, score: int) -> None:
    assert state_exact(_s(**expected), _s(**actual)) == score


@pytest.mark.parametrize(
    ("expected", "actual", "score"),
    [
        ({}, {}, 1.0),
        ({}, {"text_synonyms": ["chef"]}, 1.0),
        (
            {"destinations": ["Japan"], "max_price": 600},
            {"destinations": ["Japan"]},
            0.5,
        ),
        ({"text": "Peru"}, {"text": "peru", "sort": "price"}, 0.5),
        ({"date_mode": "start"}, {"date_mode": "fit"}, 0.0),
        (
            {"continents": ["Asia"], "travel_types": ["Hiking"], "max_price": 1500},
            {"continents": ["Asia"], "travel_types": ["Hiking"], "max_price": 1400},
            2 / 3,
        ),
    ],
)
def test_state_field_accuracy_counts_only_set_fields(
    expected: dict, actual: dict, score: float
) -> None:
    assert state_field_accuracy(_s(**expected), _s(**actual)) == pytest.approx(score)


@pytest.mark.parametrize(
    ("expected_ids", "actual_ids", "score"),
    [
        ([], [], 1.0),
        ([], [7], 0.0),
        ([1, 2], [2, 9, 1], 1.0),
        ([1, 2, 3, 4], [4, 5], 0.25),
        ([1], [], 0.0),
    ],
)
def test_trip_recall(expected_ids: list, actual_ids: list, score: float) -> None:
    assert trip_recall(expected_ids, actual_ids) == score


@pytest.mark.parametrize(
    ("must_not_include", "actual_ids", "count"),
    [([], [1, 2], 0), ([3], [1, 2], 0), ([2, 3, 9], [1, 2, 3], 2)],
)
def test_trip_violations_count_forbidden_trips_returned(
    must_not_include: list, actual_ids: list, count: int
) -> None:
    assert trip_violations(must_not_include, actual_ids) == count


@pytest.mark.parametrize(
    ("expected_ids", "actual_ids", "score"),
    [([8, 28, 15], [8, 28, 15], 1), ([8, 28, 15], [28, 8, 15], 0), ([8], [8, 2], 0)],
)
def test_trip_order_needs_the_exact_sequence(
    expected_ids: list, actual_ids: list, score: int
) -> None:
    assert trip_order(expected_ids, actual_ids) == score


def _call(name: str, faq_ids: list[int], is_error: bool = False) -> ToolCallTrace:
    return ToolCallTrace(
        name=name,
        arguments={},
        is_error=is_error,
        error=None,
        duration_ms=1.0,
        faq_ids=faq_ids,
    )


@pytest.mark.parametrize(
    ("calls", "score"),
    [
        ([_call("answer_faq", [48, 7, 6])], 1),
        ([_call("answer_faq", [7]), _call("answer_faq", [48])], 1),
        ([_call("answer_faq", [7, 6])], 0),
        ([_call("update_search_state", [])], 0),
        ([], 0),
    ],
    ids=["returned", "across-calls", "wrong-faqs", "no-faq-call", "no-call"],
)
def test_faq_match_needs_answer_faq_to_return_the_expected_ids(
    calls: list, score: int
) -> None:
    assert faq_match([48], calls) == score


@pytest.mark.parametrize(
    ("expected", "actual", "score"),
    [
        ([], [], 1),
        (["Keep cooking class, change dates"], ["Keep cooking class, change dates"], 1),
        (["Keep cooking class, change dates"], ["Change dates"], 0),
        (["Change dates"], [], 0),
    ],
)
def test_alternatives_match(expected: list, actual: list, score: int) -> None:
    assert alternatives_match(expected, actual) == score


TODAY = date(2026, 10, 16)


def _dep(
    id_: str,
    status: SalesStatus = SalesStatus.CONFIRMED,
    seats_left: int = 5,
    start: date = TODAY,
) -> Departure:
    return Departure.model_validate(
        {
            "id": id_,
            "startingDate": start,
            "endingDate": start + timedelta(days=7),
            "priceEur": 900,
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


@pytest.fixture(scope="module")
def base_trip() -> Trip:
    return get_catalog().trips[0]


def _setup(
    base_trip: Trip,
    raw: Departure,
    *,
    in_alternative: bool = False,
    travelers: int | None = None,
) -> tuple[SearchResponse, Catalog]:
    """Return a response showing departures "ok" and `raw.id`, and a catalog.

    The catalog holds `raw`; the response shows a clean copy with the same id,
    so a counted Leak proves the check reads the catalog, not the response.
    """
    catalog = Catalog(
        trips=(base_trip.model_copy(update={"departures": [_dep("ok"), raw]}),),
        faqs=(),
    )
    shown = [base_trip.model_copy(update={"departures": [_dep("ok"), _dep(raw.id)]})]
    alternatives = []
    if in_alternative:
        alternatives = [
            AlternativeOut(
                relaxed=Constraint.DATES, kept=[], label="Change dates", results=shown
            )
        ]
        shown = []
    response = SearchResponse(
        state=SearchState(travelers=travelers),
        results=shown,
        total_trips=len(shown),
        total_departures=2 * len(shown),
        alternatives=alternatives,
        no_results=None,
        suggestions=[],
    )
    return response, catalog


def test_clean_response_has_no_leaks(base_trip: Trip) -> None:
    response, catalog = _setup(base_trip, _dep("x"), travelers=5)
    assert leaks(response, catalog, TODAY) == 0


@pytest.mark.parametrize(
    "raw",
    [
        _dep("x", status=SalesStatus.SOLD_OUT),
        _dep("x", status=SalesStatus.WAITING_LIST),
        _dep("x", status=SalesStatus.NOT_AVAILABLE),
        _dep("x", seats_left=0),
        _dep("x", start=TODAY - timedelta(days=1)),
    ],
    ids=["sold-out", "waiting-list", "not-available", "zero-seats", "past"],
)
@pytest.mark.parametrize("in_alternative", [False, True], ids=["results", "alt"])
def test_planted_leak_is_counted(
    base_trip: Trip, raw: Departure, in_alternative: bool
) -> None:
    response, catalog = _setup(base_trip, raw, in_alternative=in_alternative)
    assert leaks(response, catalog, TODAY) == 1


@pytest.mark.parametrize(
    "shown",
    [
        _dep("x", status=SalesStatus.SOLD_OUT),
        _dep("x", seats_left=0),
        _dep("x", start=TODAY - timedelta(days=1)),
    ],
    ids=["sold-out", "zero-seats", "past"],
)
def test_shown_departure_that_is_bookable_rejects_is_a_leak(
    base_trip: Trip, shown: Departure
) -> None:
    # The catalog holds a clean "x", so only the is_bookable check on the
    # departure as shown can flag it.
    response, catalog = _setup(base_trip, _dep("x"))
    trip = response.results[0]
    response.results[0] = trip.model_copy(update={"departures": [_dep("ok"), shown]})

    assert leaks(response, catalog, TODAY) == 1


def test_travelers_above_seats_left_is_a_leak(base_trip: Trip) -> None:
    response, catalog = _setup(base_trip, _dep("x", seats_left=2), travelers=3)
    assert leaks(response, catalog, TODAY) == 1


def test_departure_missing_from_catalog_is_a_leak(base_trip: Trip) -> None:
    response, _ = _setup(base_trip, _dep("x"))
    assert leaks(response, Catalog(trips=(), faqs=()), TODAY) == 2


def _turn(**fields: object) -> Turn:
    return Turn.model_validate(
        {"message": "m", "expected_state": {}, "expected_labels": []} | fields
    )


def test_a_sort_case_must_give_expected_trip_ids_not_must_include() -> None:
    with pytest.raises(ValueError, match="sort case"):
        _turn(expected_state={"sort": "price"}, must_include=[1])


def test_score_turn_bundles_every_score(base_trip: Trip) -> None:
    response, catalog = _setup(
        base_trip, _dep("x", status=SalesStatus.SOLD_OUT), in_alternative=True
    )
    scores = score_turn(
        turn=_turn(
            expected_state={"travelers": 2},
            expected_trip_ids=[],
            expected_labels=["Change dates"],
        ),
        response=response,
        tool_calls=[],
        catalog=catalog,
        today=TODAY,
    )
    assert scores == TurnScores(
        state_exact=0,
        state_field_accuracy=0.0,
        trip_recall=1.0,
        trip_violations=0,
        trip_order=None,
        alternatives_match=1,
        faq_match=None,
        leaks=1,
    )


def test_score_turn_uses_must_include_and_must_not_include(base_trip: Trip) -> None:
    response, catalog = _setup(base_trip, _dep("x"))
    shown = response.results[0].id

    scores = score_turn(
        turn=_turn(must_include=[shown, 999], must_not_include=[shown]),
        response=response,
        tool_calls=[],
        catalog=catalog,
        today=TODAY,
    )

    assert (scores.trip_recall, scores.trip_violations) == (0.5, 1)


def test_score_turn_checks_order_only_in_sort_cases(base_trip: Trip) -> None:
    response, catalog = _setup(base_trip, _dep("x"))
    shown = response.results[0].id
    turn = _turn(expected_state={"sort": "rating"}, expected_trip_ids=[shown])

    scores = score_turn(
        turn=turn, response=response, tool_calls=[], catalog=catalog, today=TODAY
    )

    assert scores.trip_order == 1


def test_score_turn_scores_faqs_only_when_expected(base_trip: Trip) -> None:
    response, catalog = _setup(base_trip, _dep("x"))
    turn = _turn(expected_trip_ids=[], expected_faq_ids=[4])

    scores = score_turn(
        turn=turn,
        response=response,
        tool_calls=[_call("answer_faq", [4, 8])],
        catalog=catalog,
        today=TODAY,
    )

    assert scores.faq_match == 1


def _scores(**fields: object) -> TurnScores:
    base = {
        "state_exact": 1,
        "state_field_accuracy": 1.0,
        "trip_recall": 1.0,
        "trip_violations": 0,
        "alternatives_match": 1,
        "leaks": 0,
    }
    return TurnScores.model_validate(base | fields)


def test_aggregate_takes_means_and_sums_counts() -> None:
    turns = [
        _scores(trip_order=1, faq_match=None),
        _scores(
            state_exact=0,
            state_field_accuracy=0.5,
            trip_recall=0.0,
            trip_violations=2,
            trip_order=0,
            alternatives_match=0,
            leaks=3,
        ),
        _scores(faq_match=1),
    ]
    assert aggregate(turns) == TurnScores(
        state_exact=2 / 3,
        state_field_accuracy=2.5 / 3,
        trip_recall=2 / 3,
        trip_violations=2,
        trip_order=0.5,
        alternatives_match=2 / 3,
        faq_match=1.0,
        leaks=3,
    )


def test_aggregate_of_scores_that_never_apply_is_none() -> None:
    assert aggregate([_scores(), _scores()]).trip_order is None
