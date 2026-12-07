"""Pure per-turn scorers for the eval runner (no LLM, no Langfuse)."""

from datetime import date
from statistics import mean

from catalog import Catalog, SalesStatus
from pydantic import BaseModel
from search.response import SearchResponse
from search.state import SearchState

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

    Checks the results and every Alternative's results against the raw catalog
    fields, on purpose without the bookable module. A departure missing from
    the catalog counts as a Leak.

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
        _is_leak(d.id, catalog, today, travelers) for t in trips for d in t.departures
    )


class TurnScores(BaseModel):
    """Scores for one turn, or a run's aggregate of them.

    Attributes:
        state_exact: 0/1 per turn; mean over a run.
        state_field_accuracy: 0-1 per turn; mean over a run.
        trip_recall: 0-1 per turn; mean over a run.
        alternatives_match: 0/1 per turn; mean over a run.
        leaks: Leak count per turn; sum over a run.
    """

    state_exact: float
    state_field_accuracy: float
    trip_recall: float
    alternatives_match: float
    leaks: int


def score_turn(
    *,
    expected_state: SearchState,
    expected_trip_ids: list[int],
    expected_labels: list[str],
    response: SearchResponse,
    catalog: Catalog,
    today: date,
) -> TurnScores:
    """Judge one turn against its expectations.

    Args:
        expected_state: The expected state after the turn.
        expected_trip_ids: Trip IDs the results should contain.
        expected_labels: Expected Alternative labels, in order.
        response: The turn's response.
        catalog: The source catalog.
        today: Demo today.

    Returns:
        Every score for the turn.
    """
    return TurnScores(
        state_exact=state_exact(expected_state, response.state),
        state_field_accuracy=state_field_accuracy(expected_state, response.state),
        trip_recall=trip_recall(expected_trip_ids, [t.id for t in response.results]),
        alternatives_match=alternatives_match(
            expected_labels, [a.label for a in response.alternatives]
        ),
        leaks=leaks(response, catalog, today),
    )


def aggregate(turns: list[TurnScores]) -> TurnScores:
    """Combine a run's turn scores: means, except `leaks`, which is summed.

    Args:
        turns: At least one turn's scores.

    Returns:
        The run-level scores.
    """
    return TurnScores(
        state_exact=mean(t.state_exact for t in turns),
        state_field_accuracy=mean(t.state_field_accuracy for t in turns),
        trip_recall=mean(t.trip_recall for t in turns),
        alternatives_match=mean(t.alternatives_match for t in turns),
        leaks=sum(t.leaks for t in turns),
    )
