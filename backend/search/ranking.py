from catalog import Trip
from search.results import TripHit
from search.state import SearchState


def match_score(trip: Trip, state: SearchState, text: float) -> float:
    """Return the match score: text score plus mood fit, nothing else.

    Mood fit is the mean over requested moods of min(trip_score / min_score, 1).

    Args:
        trip: The trip to score.
        state: The search state; its `moods` map mood to minimum score.
        text: The trip's text score.

    Returns:
        The match score.
    """
    if not state.moods:
        return text
    fits = [
        min(trip.moods.get(mood, 0) / minimum, 1.0) if minimum else 1.0
        for mood, minimum in state.moods.items()
    ]
    return text + sum(fits) / len(fits)


def default_order(hits: list[TripHit]) -> list[TripHit]:
    """Order hits by match score descending, earliest matching departure, trip id.

    Nested departures are ordered by start date, then id. Explicit sort builds
    on this later.

    Args:
        hits: Hits with non-empty departures.

    Returns:
        New hits, ordered.
    """
    ordered = [
        hit.model_copy(
            update={
                "departures": tuple(
                    sorted(hit.departures, key=lambda d: (d.start_date, d.id))
                )
            }
        )
        for hit in hits
    ]
    return sorted(
        ordered, key=lambda h: (-h.score, h.departures[0].start_date, h.trip.id)
    )
