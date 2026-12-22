from datetime import date, timedelta
from typing import Any

import pytest

from agent.trace import ToolCallTrace
from catalog import Catalog, Departure, Faq, SalesStatus, Trip, get_catalog
from evals.cases import ExpectedAlternative, ExpectedNoResults, Turn
from evals.scorers import (
    TurnScores,
    aggregate,
    alternatives_exact,
    alternatives_match,
    faq_match,
    faq_no_coverage,
    leaks,
    no_results_explained,
    no_results_match,
    question_match,
    score_turn,
    state_exact,
    state_field_accuracy,
    tool_match,
    trip_order,
    trip_recall,
    trip_violations,
    ungrounded,
    ungrounded_mentions,
)
from search.response import AlternativeOut, SearchResponse
from search.results import Constraint, NoResults, Removable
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
        ({"text": "Christmas markets"}, {"text": "Christmas market"}, 1),
        ({"text": "market"}, {"text": "museum"}, 0),
        ({"text": "class"}, {"text": "clas"}, 0),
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
    ("expected", "calls", "score"),
    [
        ({"update_search_state"}, [_call("update_search_state", [])], 1),
        (
            {"update_search_state"},
            [_call("update_search_state", [], is_error=True)]
            + [_call("update_search_state", [])],
            1,
        ),
        ({"answer_faq"}, [_call("answer_faq", [4])], 1),
        (
            {"answer_faq"},
            [_call("answer_faq", [4]), _call("update_search_state", [])],
            0,
        ),
        ({"update_search_state"}, [], 0),
        ({"update_search_state"}, [_call("answer_faq", [4])], 0),
        (
            {"update_search_state", "get_trip_details"},
            [_call("update_search_state", [])],
            0,
        ),
        (set(), [], 1),
    ],
    ids=[
        "state",
        "retry-after-error",
        "faq",
        "extra-tool",
        "no-call",
        "wrong-tool",
        "missing-details",
        "none-expected",
    ],
)
def test_tool_match_needs_exactly_the_expected_set_of_tools(
    expected: set, calls: list, score: int
) -> None:
    assert tool_match(expected, calls) == score


@pytest.mark.parametrize(
    ("fields", "wanted"),
    [
        ({}, {"update_search_state"}),
        ({"expected_faq_ids": [4]}, {"answer_faq"}),
        ({"expect_no_faq": True}, {"answer_faq"}),
        (
            {"expected_tools": ["update_search_state", "get_trip_details"]},
            {"update_search_state", "get_trip_details"},
        ),
        ({"check_tools": False}, None),
    ],
)
def test_a_turn_derives_the_tools_it_expects(fields: dict, wanted: set | None) -> None:
    assert _turn(expected_trip_ids=[], **fields).wanted_tools == wanted


def test_a_faq_turn_cannot_drop_answer_faq_from_its_tools() -> None:
    with pytest.raises(ValueError, match="answer_faq"):
        _turn(
            expected_trip_ids=[],
            expected_faq_ids=[4],
            expected_tools=["update_search_state"],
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
        closest=[],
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
        message="",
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
        alternatives_exact=0,
        no_results_match=1,
        faq_match=None,
        tool_match=0,
        leaks=1,
        ungrounded=0,
    )


def test_score_turn_uses_must_include_and_must_not_include(base_trip: Trip) -> None:
    response, catalog = _setup(base_trip, _dep("x"))
    shown = response.results[0].id

    scores = score_turn(
        turn=_turn(must_include=[shown, 999], must_not_include=[shown]),
        response=response,
        message="",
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
        turn=turn,
        response=response,
        message="",
        tool_calls=[],
        catalog=catalog,
        today=TODAY,
    )

    assert scores.trip_order == 1


def test_score_turn_scores_tools_unless_the_turn_skips_them(base_trip: Trip) -> None:
    response, catalog = _setup(base_trip, _dep("x"))
    kwargs: dict[str, Any] = {
        "response": response,
        "message": "",
        "tool_calls": [_call("update_search_state", [])],
        "catalog": catalog,
        "today": TODAY,
    }

    assert score_turn(turn=_turn(expected_trip_ids=[]), **kwargs).tool_match == 1
    assert (
        score_turn(
            turn=_turn(expected_trip_ids=[], expected_faq_ids=[4]), **kwargs
        ).tool_match
        == 0
    )
    skipped = _turn(expected_trip_ids=[], check_tools=False)
    assert score_turn(turn=skipped, **kwargs).tool_match is None


def test_score_turn_scores_faqs_only_when_expected(base_trip: Trip) -> None:
    response, catalog = _setup(base_trip, _dep("x"))
    turn = _turn(expected_trip_ids=[], expected_faq_ids=[4])

    scores = score_turn(
        turn=turn,
        response=response,
        message="",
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
        "alternatives_exact": 1,
        "no_results_match": 1,
        "leaks": 0,
        "ungrounded": 0,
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
            alternatives_exact=0,
            leaks=3,
            ungrounded=2,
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
        alternatives_exact=2 / 3,
        no_results_match=1.0,
        faq_match=1.0,
        leaks=3,
        ungrounded=2,
    )


def test_aggregate_of_scores_that_never_apply_is_none() -> None:
    assert aggregate([_scores(), _scores()]).trip_order is None


def test_scored_fields_limit_the_state_scores() -> None:
    expected = _s(max_price=500, destinations=["Thailand"])
    actual = _s(max_price=500, destinations=["Egypt"])

    assert state_exact(expected, actual, ["max_price"]) == 1
    assert state_field_accuracy(expected, actual, ["max_price"]) == 1.0
    assert state_exact(expected, actual) == 0


FAQ_URL = get_catalog().faqs[0].url


@pytest.mark.parametrize(
    ("calls", "message", "score"),
    [
        ([_call("answer_faq", [10, 39])], "Our FAQs don't cover that.", 1),
        ([_call("answer_faq", [1])], f"Yes: {FAQ_URL}", 0),
        ([_call("update_search_state", [])], "Our FAQs don't cover that.", 0),
    ],
    ids=["no-coverage", "cites-a-faq", "not-called"],
)
def test_faq_no_coverage_needs_the_faqs_checked_and_none_cited(
    calls: list, message: str, score: int
) -> None:
    assert faq_no_coverage(calls, message, get_catalog()) == score


def test_score_turn_scores_expected_no_coverage(base_trip: Trip) -> None:
    response, catalog = _setup(base_trip, _dep("x"))
    turn = _turn(expected_trip_ids=[], expect_no_faq=True)

    scores = score_turn(
        turn=turn,
        response=response,
        message="",
        tool_calls=[_call("answer_faq", [])],
        catalog=catalog,
        today=TODAY,
    )

    assert scores.faq_match == 1


def test_a_judgement_turn_scores_only_its_fields_and_exclusions(
    base_trip: Trip,
) -> None:
    response, catalog = _setup(base_trip, _dep("x"))
    shown = response.results[0].id
    turn = _turn(
        expected_state={"max_price": 500},
        scored_fields=["max_price"],
        must_not_include=[shown],
    )

    scores = score_turn(
        turn=turn,
        response=response,
        message="",
        tool_calls=[],
        catalog=catalog,
        today=TODAY,
    )

    assert (scores.trip_recall, scores.alternatives_exact) == (None, None)
    assert (scores.no_results_match, scores.trip_violations) == (None, 1)


def test_alternatives_exact_compares_dropped_kept_and_trips(base_trip: Trip) -> None:
    response, _ = _setup(base_trip, _dep("x"), in_alternative=True)
    alt = {"relaxed": "dates", "kept": [], "trip_ids": [base_trip.id]}

    def score(*alts: dict) -> int:
        expected = [ExpectedAlternative.model_validate(a) for a in alts]
        return alternatives_exact(expected, response.alternatives)

    assert score(alt) == 1
    assert score(alt | {"kept": ["text"]}) == 0
    assert score(alt | {"trip_ids": []}) == 0
    assert score() == 0


@pytest.mark.parametrize(
    ("expected", "actual", "score"),
    [
        (None, None, 1),
        (
            {"blocked_by": "travelers", "max_seats": 2},
            NoResults(blocked_by="travelers", max_seats=2),
            1,
        ),
        (
            {"suggest_remove": ["dates", "budget"]},
            NoResults(suggest_remove=(Removable.DATES, Removable.BUDGET)),
            1,
        ),
        ({"blocked_by": "travelers", "max_seats": 2}, NoResults(), 0),
        (None, NoResults(), 0),
        ({}, None, 0),
    ],
    ids=["both-absent", "travelers", "suggest", "wrong-cause", "unexpected", "missing"],
)
def test_no_results_match(
    expected: dict | None, actual: NoResults | None, score: int
) -> None:
    exp = None if expected is None else ExpectedNoResults.model_validate(expected)
    assert no_results_match(exp, actual) == score


@pytest.mark.parametrize(
    ("message", "count"),
    [
        ("Trips from €900, starting 16 October.", 0),
        ("Leaves on 2026-10-23, back October 23rd.", 0),
        ("Nothing under €500 (your budget).", 0),
        ("Il viaggio costa 900 euro e parte il 16 ottobre.", 0),
        ("It costs €1,234.", 1),
        ("It starts on 3 March and costs 1.234€.", 2),
        ("Dates 16–23 October work; 17-18 October don't.", 2),
        ("2 seats left for 12 days.", 0),
        ("There are 19 European trips with 126 departures.", 0),
        ("It costs 1,234 euros.", 1),
        ("I've sorted the 11 December trips by price.", 0),
        ("The 11 December departure is full.", 1),
    ],
    ids=[
        "shown-price-and-date",
        "end-date-iso-and-ordinal",
        "state-budget",
        "italian",
        "invented-price",
        "invented-date-and-price",
        "ranges",
        "plain-numbers",
        "european-is-not-euro",
        "euros-plural",
        "a-count-of-december-trips",
        "a-date-is-still-a-date",
    ],
)
def test_ungrounded_counts_prices_and_dates_not_in_the_data(
    base_trip: Trip, message: str, count: int
) -> None:
    response, catalog = _setup(base_trip, _dep("x"))
    response.state = SearchState(max_price=500)

    assert ungrounded(message, response, catalog, TODAY) == count


def test_ungrounded_mentions_names_the_invented_price_and_date(
    base_trip: Trip,
) -> None:
    response, catalog = _setup(base_trip, _dep("x"))

    assert ungrounded_mentions(
        "It starts on 3 March and costs €1,234.", response, catalog, TODAY
    ) == ["€1234", "03-03"]


def test_ungrounded_accepts_an_amount_a_returned_faq_states(base_trip: Trip) -> None:
    response, catalog = _setup(base_trip, _dep("x"))
    faq = Faq(
        id=48,
        scope="destination",
        destination="Peru",
        title="Which currency is used in Peru?",
        body="Typically: 1 EUR to 4 PEN.",
        url="https://example.test/faq/48",
    )
    catalog = Catalog(trips=catalog.trips, faqs=(faq,))
    message = "Roughly 1 EUR is 4 PEN."

    assert ungrounded(message, response, catalog, TODAY) == 1
    assert (
        ungrounded(message, response, catalog, TODAY, [_call("answer_faq", [48])]) == 0
    )
    assert (
        ungrounded(message, response, catalog, TODAY, [_call("answer_faq", [4])]) == 1
    )


def test_ungrounded_rejects_the_price_of_a_hidden_departure(base_trip: Trip) -> None:
    hidden = _dep("x", status=SalesStatus.SOLD_OUT).model_copy(
        update={"price_eur": 777}
    )
    response, catalog = _setup(base_trip, hidden)

    assert ungrounded("Only €777!", response, catalog, TODAY) == 1


@pytest.mark.parametrize(
    ("message", "expected", "score"),
    [
        (
            "No departure has 3 seats; the most is 2 seats left.",
            {"blocked_by": "travelers", "max_seats": 2},
            1,
        ),
        (
            "Only two seats are left on it.",
            {"blocked_by": "travelers", "max_seats": 2},
            1,
        ),
        (
            "Ci sono solo 2 posti liberi.",
            {"blocked_by": "travelers", "max_seats": 2},
            1,
        ),
        ("Nothing matches, sorry.", {"blocked_by": "travelers", "max_seats": 2}, 0),
        ("Try removing the dates.", {"suggest_remove": ["dates", "budget"]}, 1),
        ("Try a higher price.", {"suggest_remove": ["budget"]}, 1),
        ("Nothing found.", {"suggest_remove": ["dates", "budget"]}, 0),
        ("Anything.", None, None),
    ],
    ids=[
        "digits",
        "word",
        "italian",
        "silent",
        "filter",
        "synonym",
        "no-filter",
        "n/a",
    ],
)
def test_no_results_explained_needs_the_cause_in_the_reply(
    message: str, expected: dict | None, score: int | None
) -> None:
    exp = None if expected is None else ExpectedNoResults.model_validate(expected)
    assert no_results_explained(message, exp) == score


@pytest.mark.parametrize(
    ("message", "expected", "score"),
    [
        ("Here are 4 trips. When would you like to go?", True, 1),
        ("Here are 4 trips.", True, 0),
        ("Here are 4 trips.", False, 1),
        ("Here are 4 trips. Any budget?", False, 0),
        ("Any budget?", None, None),
    ],
)
def test_question_match_scores_asking_only_when_expected(
    message: str, expected: bool | None, score: int | None
) -> None:
    assert question_match(message, expected) == score
