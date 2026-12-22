from datetime import date

from catalog import Catalog
from search.hits import scored_hits
from search.ranking import sorted_order
from search.relaxation import closest_trips, relax, set_constraints
from search.results import NoResults, SearchResult, TripHit
from search.state import SearchState


def search(
    state: SearchState, catalog: Catalog, today: date, *, limit: int = 10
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

    Raises:
        ValueError: `state` names a destination, continent, travel type or mood
            that is not in `catalog`.

    Returns:
        The result; `total_trips` and `total_departures` count matching trips
        and their matching departures before the `limit` cut.
    """
    state.check_against(catalog)
    ordered = _strict_hits(state, catalog, today)
    alternatives = ()
    closest = ()
    no_results = None
    if not ordered:
        no_results = _travelers_cause(state, catalog, today)
        alternatives = relax(state, catalog, today)
        if not alternatives:
            closest = closest_trips(state, catalog, today)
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


def _strict_hits(state: SearchState, catalog: Catalog, today: date) -> list[TripHit]:
    hits = scored_hits(state, catalog, today)
    return sorted_order(hits, state.sort)


def _travelers_cause(
    state: SearchState, catalog: Catalog, today: date
) -> NoResults | None:
    """Name `travelers` as the cause when the strict search is non-empty without it."""
    if state.travelers is None:
        return None
    hits = _strict_hits(state.model_copy(update={"travelers": None}), catalog, today)
    if not hits:
        return None
    seats = max(d.seats_left for h in hits for d in h.departures)
    return NoResults(blocked_by="travelers", max_seats=seats)
