"""`get_trip_details`: one trip's details and its bookable departures.

The details inform the model's message only; the response's results still
come from the state's search (ADR-0008).
"""

from typing import Literal

from pydantic import BaseModel, ConfigDict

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


def build(catalog: Catalog) -> Tool:
    """Build the tool; `trip_id` is an enum of the catalog's trip ids."""
    trip_ids = sorted(t.id for t in catalog.trips)
    trip_id_enum = Literal[tuple(trip_ids)]  # type: ignore[valid-type]

    class GetTripDetailsArgs(BaseModel):
        """Get one trip's description, itinerary highlights, moods, rating and all
        its bookable departures.

        Use when: the user asks about one specific trip from the results (its
        itinerary, what it includes, other dates).
        Don't use when: the user wants to find or filter trips (use
        update_search_state) or asks a practical question (use answer_faq). It
        does not search and does not change the results shown.
        """

        model_config = ConfigDict(extra="forbid")

        trip_id: trip_id_enum

    def handler(ctx: TurnContext, args: GetTripDetailsArgs) -> ToolOutcome:
        """Return the trip's details."""
        trip = next(t for t in ctx.catalog.trips if t.id == args.trip_id)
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
                DepartureSummary.from_departure(d)
                for d in bookable_departures(trip, ctx.today)
            ],
        )
        return ToolOutcome(details.model_dump_json())

    return Tool(
        name="get_trip_details",
        args_model=GetTripDetailsArgs,
        handler=handler,
        strict=True,
    )
