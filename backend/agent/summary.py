from datetime import date

from pydantic import BaseModel

from catalog import Departure, SalesStatus
from search import Constraint, NoResults, SearchResult, TripHit

MAX_DEPARTURES_PER_TRIP = 3


class DepartureSummary(BaseModel):
    """A departure as the model sees it."""

    id: str
    start_date: date
    end_date: date
    price_eur: int
    sales_status: SalesStatus
    seats_left: int

    @classmethod
    def from_departure(cls, d: Departure) -> "DepartureSummary":
        """Summarize a catalog departure."""
        return cls(
            id=d.id,
            start_date=d.start_date,
            end_date=d.end_date,
            price_eur=d.price_eur,
            sales_status=d.sales_status,
            seats_left=d.seats_left,
        )


class TripSummary(BaseModel):
    """A trip as the model sees it, with up to 3 matching departures.

    Attributes:
        price_from: Lowest price of ALL the trip's matching bookable
            departures, not only the ones listed.
        price_from_dates: Start and end of the departure at that price, so the
            reply never pairs it with another date (rule 5).
    """

    id: int
    title: str
    destination: str
    days: int
    price_from: int
    price_from_dates: str
    departures: list[DepartureSummary]


class AlternativeSummary(BaseModel):
    """An Alternative as the model sees it."""

    label: str
    relaxed: Constraint
    kept: list[Constraint]
    trips: list[TripSummary]


class ClosestTripSummary(BaseModel):
    """A closest trip as the model sees it."""

    missed: list[Constraint]
    trip: TripSummary


class ResultsSummary(BaseModel):
    """Trimmed search results for a tool result (keeps input tokens small).

    Attributes:
        total_trips: Matching trips before the cut.
        total_departures: Matching bookable departures before the cut.
        trips: Up to 10 trips.
        alternatives: Labelled alternatives; empty unless strict search is empty.
        closest: Closest trips; empty unless there are no trips or alternatives.
        no_results: The cause when nothing at all was found or the group is too big.
    """

    total_trips: int
    total_departures: int
    trips: list[TripSummary]
    alternatives: list[AlternativeSummary]
    closest: list[ClosestTripSummary]
    no_results: NoResults | None


def _trip(hit: TripHit) -> TripSummary:
    cheapest = min(hit.departures, key=lambda d: (d.price_eur, d.start_date))
    return TripSummary(
        id=hit.trip.id,
        title=hit.trip.title,
        destination=hit.trip.destination,
        days=hit.trip.number_of_days,
        price_from=cheapest.price_eur,
        price_from_dates=f"{cheapest.start_date} to {cheapest.end_date}",
        departures=[
            DepartureSummary.from_departure(d)
            for d in hit.departures[:MAX_DEPARTURES_PER_TRIP]
        ],
    )


def summarize(result: SearchResult) -> ResultsSummary:
    """Trim a search result to what the model needs to write its reply.

    Args:
        result: The outcome of `search()`.

    Returns:
        The summary: counts, trips, alternatives and the `no_results` cause.
    """
    return ResultsSummary(
        total_trips=result.total_trips,
        total_departures=result.total_departures,
        trips=[_trip(h) for h in result.hits],
        alternatives=[
            AlternativeSummary(
                label=a.label,
                relaxed=a.relaxed,
                kept=list(a.kept),
                trips=[_trip(h) for h in a.hits],
            )
            for a in result.alternatives
        ],
        closest=[
            ClosestTripSummary(missed=list(c.missed), trip=_trip(c.hit))
            for c in result.closest
        ],
        no_results=result.no_results,
    )
