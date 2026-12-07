from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict

from catalog import Departure, Trip


class Constraint(StrEnum):
    """A constraint that relaxation may drop (ADR-0004), in priority order."""

    DATES = "dates"
    BUDGET = "budget"
    DURATION = "duration"
    TEXT = "text"
    TRAVEL_TYPES = "travel_types"
    DESTINATION = "destination"
    CONTINENT = "continent"


class Removable(StrEnum):
    """A set filter a user could remove: the relaxable constraints plus the rest."""

    DATES = Constraint.DATES.value
    BUDGET = Constraint.BUDGET.value
    DURATION = Constraint.DURATION.value
    TEXT = Constraint.TEXT.value
    TRAVEL_TYPES = Constraint.TRAVEL_TYPES.value
    DESTINATION = Constraint.DESTINATION.value
    CONTINENT = Constraint.CONTINENT.value
    AGE = "age"
    MAX_PHYSICAL = "max_physical"
    CONFIRMED_ONLY = "confirmed_only"
    PRIVATE_ROOM = "private_room"


class _Result(BaseModel):
    model_config = ConfigDict(frozen=True)


class TripHit(_Result):
    """One trip with its matching bookable departures nested.

    Attributes:
        trip: The matching trip.
        departures: Departures that satisfy every filter jointly.
        score: Match score (text + mood fit); 0.0 until ranking adds it.
    """

    trip: Trip
    departures: tuple[Departure, ...]
    score: float = 0.0


class Alternative(_Result):
    """Results of relaxing exactly one constraint.

    Attributes:
        relaxed: The constraint that was dropped.
        kept: The other relaxable constraints that are set, in priority order.
        label: Code-built label, "Keep X, change Y".
        hits: Up to 3 hits.
    """

    relaxed: Constraint
    kept: tuple[Constraint, ...]
    label: str
    hits: tuple[TripHit, ...]


class NoResults(_Result):
    """Structured "nothing found" result that names the cause.

    Attributes:
        blocked_by: "travelers" when the group size alone causes zero results.
        max_seats: Largest seats_left among departures matching without `travelers`.
        suggest_remove: Set constraints the user could remove.
    """

    blocked_by: Literal["travelers"] | None = None
    max_seats: int | None = None
    suggest_remove: tuple[Removable, ...] = ()


class SearchResult(_Result):
    """Outcome of `search()`.

    Attributes:
        hits: Hits, cut to `limit`.
        total_trips: Number of matching trips before the cut; 0 if strict is empty.
        total_departures: Matching bookable departures summed over all matching
            trips before the cut; 0 if strict is empty.
        alternatives: Labelled alternatives; empty unless strict search is empty.
        no_results: Set only when nothing at all was found.
    """

    hits: tuple[TripHit, ...]
    total_trips: int
    total_departures: int
    alternatives: tuple[Alternative, ...] = ()
    no_results: NoResults | None = None
