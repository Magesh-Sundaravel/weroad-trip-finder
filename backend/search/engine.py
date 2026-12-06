from datetime import date

from catalog import Catalog
from search.filters import matching_departures
from search.ranking import match_score, sorted_order
from search.relaxation import relax
from search.results import SearchResult, TripHit
from search.state import SearchState
from search.text import search_terms, text_score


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
    terms = search_terms(state)
    hits = []
    for trip in catalog.trips:
        departures = matching_departures(trip, state, today)
        if not departures:
            continue
        trip_text_score = text_score(trip, terms)
        if terms and not trip_text_score:
            continue
        hits.append(
            TripHit(
                trip=trip,
                departures=tuple(departures),
                score=match_score(trip, state, trip_text_score),
            )
        )
    ordered = sorted_order(hits, state.sort)
    alternatives = () if ordered else relax(state, catalog, today)
    return SearchResult(
        hits=tuple(ordered[:limit]), total=len(ordered), alternatives=alternatives
    )
