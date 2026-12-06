from catalog import Trip
from search.results import TripHit
from search.state import SearchState, Sort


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

    Nested departures are ordered by start date, then id. `sorted_order` builds
    the explicit sorts on this.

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


def sorted_order(hits: list[TripHit], sort: Sort | None) -> list[TripHit]:
    """Order hits by an explicit sort; `None` keeps the default order.

    `price`: cheapest matching departure ascending. `date`: earliest start
    ascending. `rating`: rating descending, unrated last. Ties: match score
    descending, earliest matching departure, trip id. Nested departures are
    ordered by price for `price`, otherwise by start date.

    Args:
        hits: Hits with non-empty departures.
        sort: The explicit sort, or `None`.

    Returns:
        New hits, ordered.
    """
    if sort is None:
        return default_order(hits)
    by_price = sort is Sort.PRICE
    ordered = [
        hit.model_copy(
            update={
                "departures": tuple(
                    sorted(
                        hit.departures,
                        key=lambda d: (
                            (d.price_eur, d.start_date, d.id)
                            if by_price
                            else (d.start_date, d.id)
                        ),
                    )
                )
            }
        )
        for hit in hits
    ]

    def key(hit: TripHit) -> tuple:
        first = min(d.start_date for d in hit.departures)
        tie = (-hit.score, first, hit.trip.id)
        if sort is Sort.PRICE:
            return (min(d.price_eur for d in hit.departures), *tie)
        if sort is Sort.DATE:
            return (first, *tie)
        rating = hit.trip.rating
        return (rating is None, -(rating.value if rating else 0.0), *tie)

    return sorted(ordered, key=key)
