from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends
from fastapi.exceptions import RequestValidationError
from pydantic import BaseModel, ConfigDict

from api.deps import get_catalog, get_today
from catalog import Catalog, Trip
from search import Constraint, NoResults, SearchResult, SearchState, TripHit, search


class SearchRequest(BaseModel):
    """Body of `POST /search`.

    Attributes:
        state: The Page state, or the state after a sidebar filter edit.
    """

    model_config = ConfigDict(extra="forbid")

    state: SearchState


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


class SearchResponse(BaseModel):
    """Search results built by code from a state.

    Attributes:
        state: The searched state.
        results: Up to 10 trips, each with only its matching bookable departures.
        total_trips: Matching trips before the cut.
        total_departures: Matching bookable departures before the cut.
        alternatives: Labelled alternatives; empty unless strict search is empty.
        no_results: Set only when nothing at all was found.
        suggestions: Clickable follow-ups built from alternatives and removable
            filters; empty when strict search has results.
    """

    state: SearchState
    results: list[Trip]
    total_trips: int
    total_departures: int
    alternatives: list[AlternativeOut]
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
        no_results=result.no_results,
        suggestions=suggestions,
    )


router = APIRouter()


@router.post("/search", response_model_by_alias=False)
def post_search(
    body: SearchRequest,
    catalog: Annotated[Catalog, Depends(get_catalog)],
    today: Annotated[date, Depends(get_today)],
) -> SearchResponse:
    """Search the given state with no LLM call.

    Raises:
        RequestValidationError: The state names a value not in the catalog (422).
    """
    try:
        body.state.check_against(catalog)
    except ValueError as exc:
        raise RequestValidationError(
            [{"type": "value_error", "loc": ("body", "state"), "msg": str(exc)}]
        ) from exc
    return build_response(body.state, search(body.state, catalog, today))
