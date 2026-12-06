from datetime import date
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field
from pydantic.alias_generators import to_camel


class SalesStatus(StrEnum):
    """Sales status of a departure, as exported."""

    PLANNED = "PLANNED"
    ALMOST_CONFIRMED = "ALMOST_CONFIRMED"
    CONFIRMED = "CONFIRMED"
    ALMOST_FULL = "ALMOST_FULL"
    NOT_AVAILABLE = "NOT_AVAILABLE"
    SOLD_OUT = "SOLD_OUT"
    WAITING_LIST = "WAITING_LIST"


class PhysicalRating(StrEnum):
    """How physically demanding a trip is."""

    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"


class FaqScope(StrEnum):
    """Whether an FAQ applies everywhere or to one destination."""

    GENERAL = "general"
    DESTINATION = "destination"


class _CatalogModel(BaseModel):
    """Base for catalog models: frozen, camelCase aliases, unknown keys ignored."""

    model_config = ConfigDict(
        frozen=True,
        extra="ignore",
        alias_generator=to_camel,
        populate_by_name=True,
    )


class Rating(_CatalogModel):
    """Average customer rating of a trip."""

    value: float
    count: int


class ItineraryDay(_CatalogModel):
    """One day of a trip itinerary."""

    day: int
    title: str
    nights: str | None = None
    highlights: list[str] = []


class Departure(_CatalogModel):
    """One dated run of a trip (the source data calls it a `tour`)."""

    id: str
    start_date: date = Field(alias="startingDate")
    end_date: date = Field(alias="endingDate")
    price_eur: int
    base_price_eur: int | None = None
    sales_status: SalesStatus
    is_confirmed: bool
    max_pax: int
    seats_left: int
    pax_booked: int
    private_room_bookable: bool
    is_women_only: bool
    age_band: str


class Trip(_CatalogModel):
    """A trip with its departures."""

    id: int
    slug: str
    url: str
    title: str
    destination: str
    # Optional until the continent map fills the nulls (#5), then required str.
    continent: str | None = None
    destination_label: str
    number_of_days: int
    starting_place: str
    ending_place: str
    travel_style: str
    travel_types: list[str]
    moods: dict[str, int]
    physical_rating: PhysicalRating
    short_description: str | None = None
    description: str
    rating: Rating | None = None
    itinerary: list[ItineraryDay]
    departures: list[Departure] = Field(alias="tours")


class Faq(_CatalogModel):
    """A support FAQ, general or tied to one destination."""

    id: int
    scope: FaqScope
    destination: str | None = None
    title: str
    body: str
    url: str
