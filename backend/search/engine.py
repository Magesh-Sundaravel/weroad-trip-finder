from collections.abc import Callable, Mapping
from datetime import date

from catalog import Catalog
from search.hits import scored_hits
from search.ranking import sorted_order
from search.relaxation import closest_trips, relax, set_constraints
from search.results import (
    Alternative,
    ClosestTrip,
    NoResults,
    SearchResult,
    TripHit,
)
from search.state import SearchState

# Finds the trips matching a state's text, scored by id; None means `search()`
# should match keywords in memory.
TextMatcher = Callable[[SearchState], Mapping[int, float] | None]


def match_in_memory(state: SearchState) -> None:
    """The `TextMatcher` used without Postgres: leave the text to `search()`."""


def search(
    state: SearchState,
    catalog: Catalog,
    today: date,
    *,
    limit: int = 10,
    text_scores: Mapping[int, float] | None = None,
) -> SearchResult:
    """Return bookable trips matching `state`, with matching departures nested.

    Pure and deterministic: no clock, no `get_catalog()`, no I/O. Rule 1 and all
    hard filters apply to the same departure. Values inside a list field are
    OR'd; fields are AND'd.

    Args:
        state: The structured search; unset fields are no constraint.
        catalog: The catalog to search.
        today: Demo today, passed by the caller.
        limit: Maximum number of hits returned.
        text_scores: Trips matching the state's text, by id, from the hybrid
            search (ADR-0025). None matches keywords in memory instead.

    Raises:
        ValueError: `state` names a destination, continent, travel type or mood
            that is not in `catalog`.

    Returns:
        The result; `total_trips` and `total_departures` count matching trips
        and their matching departures before the `limit` cut.
    """
    state.check_against(catalog)
    ordered = _strict_hits(state, catalog, today, text_scores)
    alternatives: tuple[Alternative, ...] = ()
    closest: tuple[ClosestTrip, ...] = ()
    no_results = None
    if not ordered:
        no_results = _travelers_cause(state, catalog, today, text_scores)
        alternatives = relax(state, catalog, today, text_scores)
        if not alternatives:
            closest = closest_trips(state, catalog, today, text_scores)
        if not (no_results or alternatives or closest):
            no_results = NoResults(suggest_remove=set_constraints(state))
    return SearchResult(
        hits=tuple(ordered[:limit]),
        total_trips=len(ordered),
        total_departures=sum(len(h.departures) for h in ordered),
        alternatives=alternatives,
        closest=closest,
        no_results=no_results,
    )


def _strict_hits(
    state: SearchState,
    catalog: Catalog,
    today: date,
    text_scores: Mapping[int, float] | None,
) -> list[TripHit]:
    hits = scored_hits(state, catalog, today, text_scores)
    return sorted_order(hits, state.sort)


def _travelers_cause(
    state: SearchState,
    catalog: Catalog,
    today: date,
    text_scores: Mapping[int, float] | None,
) -> NoResults | None:
    """Name `travelers` as the cause when the strict search is non-empty without it."""
    if state.travelers is None:
        return None
    without = state.model_copy(update={"travelers": None})
    hits = _strict_hits(without, catalog, today, text_scores)
    if not hits:
        return None
    seats = max(d.seats_left for h in hits for d in h.departures)
    return NoResults(blocked_by="travelers", max_seats=seats)
