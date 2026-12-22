from pydantic import BaseModel

from catalog import Trip
from search.results import Constraint, NoResults, SearchResult, TripHit
from search.state import SearchState


class AlternativeOut(BaseModel):
    """An Alternative as returned by the API.

    Attributes:
        relaxed: The constraint that was dropped.
        kept: The other set relaxable constraints.
        label: Code-built label, "Keep X, change Y".
        results: Trips with only their matching bookable departures nested.
    """

    relaxed: Constraint
    kept: list[Constraint]
    label: str
    results: list[Trip]


class ClosestTripOut(BaseModel):
    """A closest trip as returned by the API.

    Attributes:
        missed: The constraints the trip doesn't satisfy.
        label: Code-built label, "Doesn't match: X, Y".
        trip: The trip with only the departures that miss exactly `missed`.
    """

    missed: list[Constraint]
    label: str
    trip: Trip


class SearchResponse(BaseModel):
    """Search results built by code from a state.

    Attributes:
        state: The searched state.
        results: Up to 10 trips, each with only its matching bookable departures.
        total_trips: Matching trips before the cut.
        total_departures: Matching bookable departures before the cut.
        alternatives: Labelled alternatives; empty unless strict search is empty.
        closest: Closest trips; empty unless there are no results or alternatives.
        no_results: Set when nothing at all was found or `travelers` is the cause.
        suggestions: Clickable follow-ups built from alternatives and removable
            filters; empty when strict search has results.
    """

    state: SearchState
    results: list[Trip]
    total_trips: int
    total_departures: int
    alternatives: list[AlternativeOut]
    closest: list[ClosestTripOut]
    no_results: NoResults | None
    suggestions: list[str]


def _trip_out(hit: TripHit) -> Trip:
    """Return the hit's trip with only its matching bookable departures (rule 1)."""
    return hit.trip.model_copy(update={"departures": list(hit.departures)})


def build_response(state: SearchState, result: SearchResult) -> SearchResponse:
    """Build the API response, with Suggestions, from a search result.

    Args:
        state: The searched state.
        result: The outcome of `search(state, ...)`.

    Returns:
        The response; one suggestion per alternative label, then one per
        filter in `no_results.suggest_remove`.
    """
    suggestions = [a.label for a in result.alternatives]
    if result.no_results:
        suggestions += [
            f"Remove {f.value.replace('_', ' ')}"
            for f in result.no_results.suggest_remove
        ]
    return SearchResponse(
        state=state,
        results=[_trip_out(h) for h in result.hits],
        total_trips=result.total_trips,
        total_departures=result.total_departures,
        alternatives=[
            AlternativeOut(
                relaxed=a.relaxed,
                kept=list(a.kept),
                label=a.label,
                results=[_trip_out(h) for h in a.hits],
            )
            for a in result.alternatives
        ],
        closest=[
            ClosestTripOut(missed=list(c.missed), label=c.label, trip=_trip_out(c.hit))
            for c in result.closest
        ],
        no_results=result.no_results,
        suggestions=suggestions,
    )
