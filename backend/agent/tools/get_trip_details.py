"""`get_trip_details`: one trip's details and its bookable departures.

The details inform the model's message only; the response's results still
come from the state's search (ADR-0008).
"""

from typing import Any

from pydantic import BaseModel

from agent.context import ToolOutcome, TurnContext
from agent.summary import DepartureSummary
from agent.tools.base import Tool
from catalog import Catalog, ItineraryDay, Rating, bookable_departures


class TripDetails(BaseModel):
    """A trip as `get_trip_details` returns it to the model."""

    id: int
    title: str
    destination: str
    days: int
    description: str
    itinerary: list[ItineraryDay]
    moods: dict[str, int]
    rating: Rating | None
    departures: list[DepartureSummary]


def _trip_ids(catalog: Catalog) -> list[int]:
    return sorted(t.id for t in catalog.trips)


def input_schema(catalog: Catalog) -> dict[str, Any]:
    """Return the schema; `trip_id` is an enum of the catalog's trip ids."""
    return {
        "type": "object",
        "properties": {
            "trip_id": {"type": "integer", "enum": _trip_ids(catalog)},
        },
        "required": ["trip_id"],
        "additionalProperties": False,
    }


def run(ctx: TurnContext, args: dict[str, Any]) -> ToolOutcome:
    """Return the trip's details, or an error for an unknown id."""
    trip_id = args.get("trip_id")
    trip = next((t for t in ctx.catalog.trips if t.id == trip_id), None)
    if trip is None:
        return ToolOutcome(
            f"Unknown trip_id: {trip_id}. Use an id from a search result.",
            is_error=True,
        )
    details = TripDetails(
        id=trip.id,
        title=trip.title,
        destination=trip.destination,
        days=trip.number_of_days,
        description=trip.description,
        itinerary=trip.itinerary,
        moods=trip.moods,
        rating=trip.rating,
        departures=[
            DepartureSummary(
                id=d.id,
                start_date=d.start_date,
                end_date=d.end_date,
                price_eur=d.price_eur,
                sales_status=d.sales_status,
                seats_left=d.seats_left,
            )
            for d in bookable_departures(trip, ctx.today)
        ],
    )
    return ToolOutcome(details.model_dump_json())


TOOL = Tool(
    name="get_trip_details",
    description=(
        "Get one trip's description, itinerary highlights, moods, rating and all "
        "its bookable departures. Use it when the user asks about a specific trip "
        "from the results (itinerary, what it includes, other dates). It does not "
        "change the search or the results shown."
    ),
    strict=True,
    input_schema=input_schema,
    run=run,
)
