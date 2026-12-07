"""Pure per-turn scorers for the eval runner (no LLM, no Langfuse)."""

from datetime import date
from statistics import mean

from agent.tools.answer_faq import ANSWER_FAQ
from agent.trace import ToolCallTrace
from catalog import Catalog, SalesStatus, is_bookable
from pydantic import BaseModel
from search.response import SearchResponse
from search.state import SearchState

from evals.cases import Turn

_HIDDEN_STATUSES = {
    SalesStatus.SOLD_OUT,
    SalesStatus.NOT_AVAILABLE,
    SalesStatus.WAITING_LIST,
}
_UNSCORED = {"text_synonyms"}
_DEFAULT = SearchState()


def _norm(state: SearchState, field: str) -> object:
    """Return a field's value in its comparable form.

    Lists compare as sets, `text` as a case-insensitive token set; the rest as is.
    """
    value = getattr(state, field)
    if field == "text":
        return frozenset((value or "").lower().split())
    if isinstance(value, list):
        return frozenset(value)
    return value


def _scored_fields() -> list[str]:
    return [f for f in SearchState.model_fields if f not in _UNSCORED]


def state_exact(expected: SearchState, actual: SearchState) -> int:
    """Score 1 when every scored field matches, else 0.

    Args:
        expected: The expected state after the turn.
        actual: The state the assistant produced.

    Returns:
        1 or 0. `text_synonyms` is never scored.
    """
    return int(all(_norm(expected, f) == _norm(actual, f) for f in _scored_fields()))


def state_field_accuracy(expected: SearchState, actual: SearchState) -> float:
    """Share of set fields that match.

    A field is set when its value differs from the `SearchState` default, so a
    default `date_mode` counts as unset.

    Args:
        expected: The expected state after the turn.
        actual: The state the assistant produced.

    Returns:
        Matching fields / fields set in expected or actual, from 0 to 1;
        1 when neither sets any field.
    """
    fields = [
        f
        for f in _scored_fields()
        if _norm(expected, f) != _norm(_DEFAULT, f)
        or _norm(actual, f) != _norm(_DEFAULT, f)
    ]
    if not fields:
        return 1.0
    matches = sum(_norm(expected, f) == _norm(actual, f) for f in fields)
    return matches / len(fields)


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


def alternatives_match(expected_labels: list[str], actual_labels: list[str]) -> int:
    """Score 1 when the Alternative labels equal the expected ones, in order.

    Args:
        expected_labels: Expected Alternative labels.
        actual_labels: Labels of the response's Alternatives.

    Returns:
        1 or 0.
    """
    return int(expected_labels == actual_labels)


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
    trips = response.results + [t for a in response.alternatives for t in a.results]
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
            mean over a run.
        trip_violations: `must_not_include` trips returned per turn; sum over
            a run.
        trip_order: 0/1 for sort cases with `expected_trip_ids` only, else
            None; mean over a run.
        alternatives_match: 0/1 per turn; mean over a run.
        faq_match: 0/1 for turns with `expected_faq_ids`, else None; mean
            over a run.
        leaks: Leak count per turn; sum over a run.
    """

    state_exact: float
    state_field_accuracy: float
    trip_recall: float
    trip_violations: int
    trip_order: float | None = None
    alternatives_match: float
    faq_match: float | None = None
    leaks: int


def score_turn(
    *,
    turn: Turn,
    response: SearchResponse,
    tool_calls: list[ToolCallTrace],
    catalog: Catalog,
    today: date,
) -> TurnScores:
    """Judge one turn against its expectations.

    Args:
        turn: The golden turn, with its expectations.
        response: The turn's response.
        tool_calls: The turn's tool calls (`TurnResult.tool_calls`).
        catalog: The source catalog.
        today: Demo today.

    Returns:
        Every score for the turn.
    """
    actual_ids = [t.id for t in response.results]
    order_ids = turn.expected_trip_ids if turn.expected_state.sort is not None else None
    return TurnScores(
        state_exact=state_exact(turn.expected_state, response.state),
        state_field_accuracy=state_field_accuracy(turn.expected_state, response.state),
        trip_recall=trip_recall(turn.wanted_trip_ids, actual_ids),
        trip_violations=trip_violations(turn.must_not_include, actual_ids),
        trip_order=(
            trip_order(order_ids, actual_ids) if order_ids is not None else None
        ),
        alternatives_match=alternatives_match(
            turn.expected_labels, [a.label for a in response.alternatives]
        ),
        faq_match=(
            faq_match(turn.expected_faq_ids, tool_calls)
            if turn.expected_faq_ids
            else None
        ),
        leaks=leaks(response, catalog, today),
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
        trip_recall=mean(t.trip_recall for t in turns),
        trip_violations=sum(t.trip_violations for t in turns),
        trip_order=_mean([t.trip_order for t in turns]),
        alternatives_match=mean(t.alternatives_match for t in turns),
        faq_match=_mean([t.faq_match for t in turns]),
        leaks=sum(t.leaks for t in turns),
    )
