from datetime import date

from catalog import Catalog
from search.filters import matching_departures
from search.ranking import match_score
from search.results import TripHit
from search.state import SearchState
from search.text import is_text_match, search_terms, text_score


def scored_hits(state: SearchState, catalog: Catalog, today: date) -> list[TripHit]:
    """Return unordered hits for trips with matching departures that pass the text gate.

    The text gate: when `state` has search terms, a trip must pass `is_text_match`.

    Args:
        state: The search state.
        catalog: The catalog to search.
        today: Demo today.

    Returns:
        One hit per trip, with its matching departures and match score.
    """
    terms = search_terms(state)
    hits = []
    for trip in catalog.trips:
        departures = matching_departures(trip, state, today)
        if not departures:
            continue
        if not is_text_match(trip, terms):
            continue
        hits.append(
            TripHit(
                trip=trip,
                departures=tuple(departures),
                score=match_score(trip, state, text_score(trip, terms)),
            )
        )
    return hits
