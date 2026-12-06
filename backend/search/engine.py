from datetime import date

from catalog import Catalog
from search.filters import matching_departures
from search.ranking import default_order
from search.relaxation import relax
from search.results import SearchResult, TripHit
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

    Returns:
        The result; `total` counts matching trips before the `limit` cut.
    """
    hits = []
    for trip in catalog.trips:
        departures = matching_departures(trip, state, today)
        if departures:
            hits.append(TripHit(trip=trip, departures=tuple(departures)))
    ordered = default_order(hits)
    alternatives = () if ordered else relax(state, catalog, today)
    return SearchResult(
        hits=tuple(ordered[:limit]), total=len(ordered), alternatives=alternatives
    )
