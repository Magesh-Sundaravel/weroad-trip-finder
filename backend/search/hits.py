from collections.abc import Mapping
from datetime import date

from catalog import Catalog
from search.filters import matching_departures
from search.ranking import match_score
from search.results import TripHit
from search.state import SearchState
from search.text import is_text_match, search_terms, text_score


def scored_hits(
    state: SearchState,
    catalog: Catalog,
    today: date,
    text_scores: Mapping[int, float] | None = None,
) -> list[TripHit]:
    """Return unordered hits for trips with matching departures that pass the text gate.

    The text gate: when `state` has text, a trip must be in `text_scores`, or pass
    `is_text_match` when there are none.

    Args:
        state: The search state.
        catalog: The catalog to search.
        today: Demo today.
        text_scores: Hybrid search scores by trip id (ADR-0025), or None to match
            keywords in memory.

    Returns:
        One hit per trip, with its matching departures and match score.
    """
    terms = search_terms(state)
    hits = []
    for trip in catalog.trips:
        departures = matching_departures(trip, state, today)
        if not departures:
            continue
        if text_scores is not None and state.text:
            if trip.id not in text_scores:
                continue
            text = text_scores[trip.id]
        elif is_text_match(trip, terms):
            text = text_score(trip, terms)
        else:
            continue
        hits.append(
            TripHit(
                trip=trip,
                departures=tuple(departures),
                score=match_score(trip, state, text),
            )
        )
    return hits
