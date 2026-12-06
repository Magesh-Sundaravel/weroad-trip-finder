from search.results import TripHit


def default_order(hits: list[TripHit]) -> list[TripHit]:
    """Order hits by earliest matching departure, then trip id.

    Nested departures are ordered by start date, then id. Match score and
    explicit sort build on this later.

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
    return sorted(ordered, key=lambda h: (h.departures[0].start_date, h.trip.id))
