"""Pure per-turn scorers for the eval runner (no LLM, no Langfuse)."""

import re
from collections.abc import Sequence
from datetime import date
from statistics import mean

from pydantic import BaseModel

from agent.tools.answer_faq import ANSWER_FAQ
from agent.trace import ToolCallTrace
from catalog import Catalog, SalesStatus, Trip, is_bookable
from evals.cases import ExpectedAlternative, ExpectedNoResults, Turn
from search.response import AlternativeOut, SearchResponse
from search.results import NoResults, Removable
from search.state import SearchState

_HIDDEN_STATUSES = {
    SalesStatus.SOLD_OUT,
    SalesStatus.NOT_AVAILABLE,
    SalesStatus.WAITING_LIST,
}
_UNSCORED = {"text_synonyms"}
_DEFAULT = SearchState()


def _singular(word: str) -> str:
    """Drop a plural "s" so "markets" and "market" compare equal (not "ss")."""
    if len(word) > 3 and word.endswith("s") and not word.endswith("ss"):
        return word[:-1]
    return word


def _norm(state: SearchState, field: str) -> object:
    """Return a field's value in its comparable form.

    Lists compare as sets, `text` as a case-insensitive token set ignoring a
    plural "s"; the rest as is.
    """
    value = getattr(state, field)
    if field == "text":
        return frozenset(_singular(w) for w in (value or "").lower().split())
    if isinstance(value, list):
        return frozenset(value)
    return value


def _scored_fields(only: list[str] | None = None) -> list[str]:
    return [
        f
        for f in SearchState.model_fields
        if f not in _UNSCORED and (only is None or f in only)
    ]


def state_exact(
    expected: SearchState, actual: SearchState, fields: list[str] | None = None
) -> int:
    """Score 1 when every scored field matches, else 0.

    Args:
        expected: The expected state after the turn.
        actual: The state the assistant produced.
        fields: Only these fields are scored; None scores them all.

    Returns:
        1 or 0. `text_synonyms` is never scored.
    """
    return int(
        all(_norm(expected, f) == _norm(actual, f) for f in _scored_fields(fields))
    )


def state_field_accuracy(
    expected: SearchState, actual: SearchState, fields: list[str] | None = None
) -> float:
    """Share of set fields that match.

    A field is set when its value differs from the `SearchState` default, so a
    default `date_mode` counts as unset.

    Args:
        expected: The expected state after the turn.
        actual: The state the assistant produced.
        fields: Only these fields are scored; None scores them all.

    Returns:
        Matching fields / fields set in expected or actual, from 0 to 1;
        1 when neither sets any field.
    """
    set_fields = [
        f
        for f in _scored_fields(fields)
        if _norm(expected, f) != _norm(_DEFAULT, f)
        or _norm(actual, f) != _norm(_DEFAULT, f)
    ]
    if not set_fields:
        return 1.0
    matches = sum(_norm(expected, f) == _norm(actual, f) for f in set_fields)
    return matches / len(set_fields)


def trip_recall(expected_ids: list[int], actual_ids: list[int]) -> float:
    """Share of expected trip IDs found in the actual results.

    Args:
        expected_ids: Trip IDs the turn should return.
        actual_ids: Trip IDs in the response's results.

    Returns:
        Found / expected, from 0 to 1. With no expected IDs: 1 when nothing
        was returned, else 0.
    """
    if not expected_ids:
        return float(not actual_ids)
    return len(set(expected_ids) & set(actual_ids)) / len(set(expected_ids))


def trip_violations(must_not_include: list[int], actual_ids: list[int]) -> int:
    """Count the forbidden trips found in the actual results.

    Args:
        must_not_include: Trip IDs the turn must not return.
        actual_ids: Trip IDs in the response's results.

    Returns:
        The number of forbidden trips returned; it should be 0.
    """
    return len(set(must_not_include) & set(actual_ids))


def trip_order(expected_ids: list[int], actual_ids: list[int]) -> int:
    """Score 1 when the results are exactly the expected trips, in order.

    Args:
        expected_ids: Trip IDs in the expected order (a sort case).
        actual_ids: Trip IDs in the response's results.

    Returns:
        1 or 0.
    """
    return int(expected_ids == actual_ids)


def faq_match(expected_faq_ids: list[int], tool_calls: list[ToolCallTrace]) -> int:
    """Score 1 when `answer_faq` returned every expected FAQ during the turn.

    Args:
        expected_faq_ids: FAQ IDs the turn should surface; not empty.
        tool_calls: The turn's tool calls.

    Returns:
        1 or 0; 0 when `answer_faq` wasn't called.
    """
    returned = {i for c in tool_calls if c.name == ANSWER_FAQ for i in c.faq_ids}
    return int(set(expected_faq_ids) <= returned)


def faq_no_coverage(
    tool_calls: list[ToolCallTrace], message: str, catalog: Catalog
) -> int:
    """Score 1 when the FAQs were checked and the reply cites none (Decision 9).

    `answer_faq` returns its best matches even when none answers the question,
    so the model decides there is no coverage; a reply that says so gives no
    FAQ url.

    Args:
        tool_calls: The turn's tool calls.
        message: The model's reply.
        catalog: The source catalog, for the FAQ urls.

    Returns:
        1 or 0; 0 when `answer_faq` wasn't called or the reply cites a FAQ.
    """
    called = any(c.name == ANSWER_FAQ and not c.is_error for c in tool_calls)
    return int(called and not any(f.url in message for f in catalog.faqs))


def tool_match(expected_tools: set[str], tool_calls: list[ToolCallTrace]) -> int:
    """Score 1 when the model called exactly the expected tools in the turn.

    A set comparison: order and repeats don't matter, so a retry after a
    rejected Patch still passes. A missing tool or an extra one scores 0.

    Args:
        expected_tools: The tool names the turn must call; may be empty.
        tool_calls: The turn's tool calls.

    Returns:
        1 or 0.
    """
    return int(expected_tools == {c.name for c in tool_calls})


def alternatives_match(expected_labels: list[str], actual_labels: list[str]) -> int:
    """Score 1 when the Alternative labels equal the expected ones, in order.

    Args:
        expected_labels: Expected Alternative labels.
        actual_labels: Labels of the response's Alternatives.

    Returns:
        1 or 0.
    """
    return int(expected_labels == actual_labels)


def alternatives_exact(
    expected: list[ExpectedAlternative], actual: list[AlternativeOut]
) -> int:
    """Score 1 when the Alternatives drop, keep and show the expected trips.

    Unlike the labels, this never depends on the model's wording.

    Args:
        expected: Expected Alternatives, in order.
        actual: The response's Alternatives.

    Returns:
        1 or 0.
    """
    got = [
        ExpectedAlternative(
            relaxed=a.relaxed, kept=a.kept, trip_ids=[t.id for t in a.results]
        )
        for a in actual
    ]
    return int(got == expected)


def no_results_match(
    expected: ExpectedNoResults | None, actual: NoResults | None
) -> int:
    """Score 1 when the "nothing found" result is the expected one, or both absent.

    Args:
        expected: The expected "nothing found" result, or None.
        actual: The response's `no_results`.

    Returns:
        1 or 0.
    """
    if expected is None or actual is None:
        return int(expected is None and actual is None)
    return int(
        expected.blocked_by == actual.blocked_by
        and expected.max_seats == actual.max_seats
        and expected.suggest_remove == list(actual.suggest_remove)
    )


_NUMBER_WORDS = [
    "zero",
    "one",
    "two",
    "three",
    "four",
    "five",
    "six",
    "seven",
    "eight",
    "nine",
    "ten",
    "eleven",
    "twelve",
    "thirteen",
    "fourteen",
    "fifteen",
    "sixteen",
    "seventeen",
    "eighteen",
    "nineteen",
    "twenty",
]
_FILTER_WORDS = {
    Removable.DATES: ("date",),
    Removable.BUDGET: ("budget", "price"),
    Removable.DURATION: ("day", "duration", "length"),
    Removable.TRAVEL_TYPES: ("travel type", "type of trip"),
}


def no_results_explained(
    message: str, expected: ExpectedNoResults | None
) -> int | None:
    """Score 1 when a "nothing found" reply names its cause (rule 2, ADR-0004).

    Code only, no LLM. Blocked by `travelers`: the reply gives the largest
    seats left (digits or an English word) within 40 characters of "seat" (or
    Italian "post-"). Otherwise: the reply names at least one filter the user
    could remove, by its name or a common word for it.

    Args:
        message: The model's reply.
        expected: The expected "nothing found" result, or None.

    Returns:
        1 or 0; None when the turn expects no "nothing found" result.
    """
    if expected is None:
        return None
    text = message.lower()
    if expected.blocked_by == "travelers":
        n = expected.max_seats
        assert n is not None  # always set when blocked by `travelers`
        number = rf"\b(?:{n}|{_NUMBER_WORDS[n]})\b" if n <= 20 else rf"\b{n}\b"
        near = rf"{number}.{{0,40}}(?:seat|post)|(?:seat|post).{{0,40}}{number}"
        return int(re.search(near, text) is not None)
    words = [
        w
        for f in expected.suggest_remove
        for w in _FILTER_WORDS.get(f, (f.value.replace("_", " "),))
    ]
    return int(any(w in text for w in words))


_MONTHS = {
    name: i
    for names in (
        (
            "january february march april may june july august september "
            "october november december"
        ),
        (
            "gennaio febbraio marzo aprile maggio giugno luglio agosto "
            "settembre ottobre novembre dicembre"
        ),
    )
    for i, name in enumerate(names.split(), 1)
}
_MONTH = "|".join(sorted(_MONTHS, key=len, reverse=True))
_PRICE = re.compile(
    r"€\s?(\d[\d.,]*\d|\d)|(\d[\d.,]*\d|\d)\s?(?:€|eur\b|euros?\b)", re.IGNORECASE
)
_ISO = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")
_DAY_MONTH = re.compile(
    rf"\b(\d{{1,2}})(?:st|nd|rd|th)?(?:\s?[–-]\s?(\d{{1,2}})(?:st|nd|rd|th)?)?\s+({_MONTH})\b(?!\s+trips\b)",
    re.IGNORECASE,
)
_MONTH_DAY = re.compile(rf"\b({_MONTH})\s+(\d{{1,2}})(?:st|nd|rd|th)?\b", re.IGNORECASE)


def _mentions(message: str) -> tuple[list[int], list[tuple[int, int]]]:
    """Return the euro amounts and (month, day) dates a reply mentions."""
    prices = [int(re.sub(r"[.,]", "", a or b)) for a, b in _PRICE.findall(message)]
    days = [(int(m), int(d)) for _, m, d in _ISO.findall(message)]
    for first, second, month in _DAY_MONTH.findall(message):
        days += [(_MONTHS[month.lower()], int(d)) for d in (first, second) if d]
    days += [(_MONTHS[m.lower()], int(d)) for m, d in _MONTH_DAY.findall(message)]
    return prices, days


def question_match(message: str, expected: bool | None) -> int | None:
    """Score 1 when the reply asks a question exactly when it should (ADR-0024).

    Code only: a reply asks something when it holds a "?".

    Args:
        message: The model's reply.
        expected: Whether a question is expected, or None.

    Returns:
        1 or 0; None when the turn expects neither.
    """
    return None if expected is None else int(("?" in message) == expected)


def _shown_trips(response: SearchResponse) -> list[Trip]:
    """Every trip the response shows: results, Alternatives and closest trips."""
    return [
        *response.results,
        *(t for a in response.alternatives for t in a.results),
        *(c.trip for c in response.closest),
    ]


def ungrounded_mentions(
    message: str,
    response: SearchResponse,
    catalog: Catalog,
    today: date,
    tool_calls: Sequence[ToolCallTrace] = (),
) -> list[str]:
    """List the prices and dates in the reply that the turn's data doesn't hold (rule 5).

    Code only, no LLM. A euro amount must be a price or pre-discount price of a
    bookable departure of a trip the response shows (in results or an
    Alternative), or the state's budget. A date (ISO, "24 October", "October
    24", "19-24 October", Italian month names) must be a start or end date of
    such a departure, a date of the state's window, or Demo today; an amount
    or date that a FAQ `answer_faq` returned this turn states is grounded too
    ("1 EUR is 4 PEN" in a currency FAQ is not a trip price); dates
    without a year compare on month and day. Trip names are not parsed: the
    trips themselves come from code and the Leak check covers them.

    Args:
        message: The model's reply.
        response: The turn's response.
        catalog: The source catalog.
        today: Demo today.
        tool_calls: The turn's tool calls, for the FAQs `answer_faq` returned.

    Returns:
        The prices ("€1909") and dates ("12-03" as month-day) mentioned that
        aren't in the data.
    """
    shown = {t.id for t in _shown_trips(response)}
    departures = [
        d
        for trip_id in shown
        if (trip := catalog.get_trip(trip_id)) is not None
        for d in trip.departures
        if is_bookable(d, today)
    ]
    state = response.state
    prices = {d.price_eur for d in departures} | {
        p
        for p in (
            *(d.base_price_eur for d in departures),
            state.min_price,
            state.max_price,
        )
        if p is not None
    }
    dates = [today, *(x for d in departures for x in (d.start_date, d.end_date))]
    dates += [x for x in (state.date_from, state.date_to) if x is not None]
    days = {(x.month, x.day) for x in dates}
    returned = {i for c in tool_calls if c.name == ANSWER_FAQ for i in c.faq_ids}
    for faq in catalog.faqs:
        if faq.id in returned:
            faq_prices, faq_days = _mentions(f"{faq.title}\n{faq.body}")
            prices |= set(faq_prices)
            days |= set(faq_days)
    said_prices, said_days = _mentions(message)
    return [f"€{p}" for p in said_prices if p not in prices] + [
        f"{m:02d}-{d:02d}" for m, d in said_days if (m, d) not in days
    ]


def ungrounded(
    message: str,
    response: SearchResponse,
    catalog: Catalog,
    today: date,
    tool_calls: Sequence[ToolCallTrace] = (),
) -> int:
    """Count the prices and dates in the reply that the data doesn't hold (rule 5).

    Args:
        message: The model's reply.
        response: The turn's response.
        catalog: The source catalog.
        today: Demo today.
        tool_calls: The turn's tool calls.

    Returns:
        The length of `ungrounded_mentions`.
    """
    return len(ungrounded_mentions(message, response, catalog, today, tool_calls))


def _is_leak(
    departure_id: str, catalog: Catalog, today: date, travelers: int | None
) -> bool:
    raw = catalog.get_departure(departure_id)
    return (
        raw is None
        or raw.sales_status in _HIDDEN_STATUSES
        or raw.seats_left == 0
        or (travelers is not None and travelers > raw.seats_left)
        or raw.start_date < today
    )


def leaks(response: SearchResponse, catalog: Catalog, today: date) -> int:
    """Count shown departures that aren't bookable (Leaks).

    Checks the results and every Alternative's results two ways; either
    failing makes a Leak, counted once per departure:
    - the raw catalog fields, on purpose without the bookable module (also
      travelers above seats left); a departure missing from the catalog
      counts as a Leak;
    - `is_bookable` on the departure as the response shows it.

    Args:
        response: The turn's response; its state gives the travelers count.
        catalog: The source catalog.
        today: Demo today.

    Returns:
        The number of Leaks; it must be 0.
    """
    trips = _shown_trips(response)
    travelers = response.state.travelers
    return sum(
        _is_leak(d.id, catalog, today, travelers) or not is_bookable(d, today)
        for t in trips
        for d in t.departures
    )


class TurnScores(BaseModel):
    """Scores for one turn, or a run's aggregate of them.

    A score that doesn't apply to a turn is None; a run's mean skips Nones.

    Attributes:
        state_exact: 0/1 per turn; mean over a run.
        state_field_accuracy: 0-1 per turn; mean over a run.
        trip_recall: 0-1 per turn, over `expected_trip_ids` or `must_include`;
            None for a `judgement` turn that names neither; mean over a run.
        trip_violations: `must_not_include` trips returned per turn; sum over
            a run.
        trip_order: 0/1 for sort cases with `expected_trip_ids` only, else
            None; mean over a run.
        alternatives_match: 0/1 on the labels for turns with
            `expected_labels`, else None; mean over a run.
        alternatives_exact: 0/1 on what each Alternative drops, keeps and
            shows; None for `judgement` turns; mean over a run.
        no_results_match: 0/1 on the "nothing found" result; None for
            `judgement` turns; mean over a run.
        tool_match: 0/1 on the set of tools called, for turns that check
            tools (all but `check_tools: false`); mean over a run.
        faq_match: 0/1 for turns with `expected_faq_ids` or `expect_no_faq`,
            else None; mean over a run.
        no_results_explained: 0/1 for turns with `expected_no_results`: the
            reply names the seat limit or a filter to remove; else None; mean
            over a run.
        question_match: 0/1 for turns with `expects_question`: the reply asks
            something or not, as expected; else None; mean over a run.
        leaks: Leak count per turn; sum over a run.
        ungrounded: Prices and dates in the reply not in the data, per turn;
            sum over a run.
    """

    state_exact: float
    state_field_accuracy: float
    trip_recall: float | None = None
    trip_violations: int
    trip_order: float | None = None
    alternatives_match: float | None = None
    alternatives_exact: float | None = None
    no_results_match: float | None = None
    no_results_explained: float | None = None
    faq_match: float | None = None
    tool_match: float | None = None
    question_match: float | None = None
    leaks: int
    ungrounded: int


def score_turn(
    *,
    turn: Turn,
    response: SearchResponse,
    message: str,
    tool_calls: list[ToolCallTrace],
    catalog: Catalog,
    today: date,
) -> TurnScores:
    """Judge one turn against its expectations.

    Args:
        turn: The golden turn, with its expectations.
        response: The turn's response.
        message: The model's reply text.
        tool_calls: The turn's tool calls (`TurnResult.tool_calls`).
        catalog: The source catalog.
        today: Demo today.

    Returns:
        Every score for the turn.
    """
    actual_ids = [t.id for t in response.results]
    order_ids = turn.expected_trip_ids if turn.expected_state.sort is not None else None
    fields = turn.scored_fields
    judged = fields is not None
    if turn.expected_faq_ids:
        faq = faq_match(turn.expected_faq_ids, tool_calls)
    elif turn.expect_no_faq:
        faq = faq_no_coverage(tool_calls, message, catalog)
    else:
        faq = None
    return TurnScores(
        state_exact=state_exact(turn.expected_state, response.state, fields),
        state_field_accuracy=state_field_accuracy(
            turn.expected_state, response.state, fields
        ),
        trip_recall=(
            trip_recall(turn.wanted_trip_ids, actual_ids)
            if turn.wanted_trip_ids or turn.expected_trip_ids is not None
            else None
        ),
        trip_violations=trip_violations(turn.must_not_include, actual_ids),
        trip_order=(
            trip_order(order_ids, actual_ids) if order_ids is not None else None
        ),
        alternatives_match=(
            alternatives_match(
                turn.expected_labels, [a.label for a in response.alternatives]
            )
            if turn.expected_labels is not None
            else None
        ),
        alternatives_exact=(
            None
            if judged
            else int(
                alternatives_exact(turn.expected_alternatives, response.alternatives)
                and turn.expected_closest_ids == [c.trip.id for c in response.closest]
            )
        ),
        no_results_match=(
            None
            if judged
            else no_results_match(turn.expected_no_results, response.no_results)
        ),
        no_results_explained=no_results_explained(message, turn.expected_no_results),
        faq_match=faq,
        tool_match=(
            None
            if turn.wanted_tools is None
            else tool_match(turn.wanted_tools, tool_calls)
        ),
        question_match=question_match(message, turn.expects_question),
        leaks=leaks(response, catalog, today),
        ungrounded=ungrounded(message, response, catalog, today, tool_calls),
    )


def _mean(values: list[float | None]) -> float | None:
    present = [v for v in values if v is not None]
    return mean(present) if present else None


def aggregate(turns: list[TurnScores]) -> TurnScores:
    """Combine a run's turn scores: means, except the counts, which are summed.

    Args:
        turns: At least one turn's scores.

    Returns:
        The run-level scores; `trip_order` and `faq_match` are None when no
        turn had them.
    """
    return TurnScores(
        state_exact=mean(t.state_exact for t in turns),
        state_field_accuracy=mean(t.state_field_accuracy for t in turns),
        trip_recall=_mean([t.trip_recall for t in turns]),
        trip_violations=sum(t.trip_violations for t in turns),
        trip_order=_mean([t.trip_order for t in turns]),
        alternatives_match=_mean([t.alternatives_match for t in turns]),
        alternatives_exact=_mean([t.alternatives_exact for t in turns]),
        no_results_match=_mean([t.no_results_match for t in turns]),
        no_results_explained=_mean([t.no_results_explained for t in turns]),
        faq_match=_mean([t.faq_match for t in turns]),
        tool_match=_mean([t.tool_match for t in turns]),
        question_match=_mean([t.question_match for t in turns]),
        leaks=sum(t.leaks for t in turns),
        ungrounded=sum(t.ungrounded for t in turns),
    )
