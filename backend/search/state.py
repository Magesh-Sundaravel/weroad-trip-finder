from datetime import date
from enum import StrEnum
from typing import Self

from pydantic import BaseModel, ConfigDict, Field, StrictInt, model_validator

from catalog import Catalog, PhysicalRating
from catalog.continents import NEARBY_BY_UNOFFERED_PLACE


class DateMode(StrEnum):
    """How the date window applies to a departure."""

    FIT = "fit"
    START = "start"


class Sort(StrEnum):
    """Explicit result ordering."""

    PRICE = "price"
    DATE = "date"
    RATING = "rating"


def _check_known(field: str, values: list[str], known: set[str]) -> None:
    unknown = sorted(set(values) - known)
    if unknown:
        raise ValueError(
            f"Unknown {field}: {', '.join(unknown)}. Valid: {', '.join(sorted(known))}"
        )


class SearchState(BaseModel):
    """The structured search the LLM updates and the search module reads.

    Unset means `None` or an empty list. Values inside a list field are OR'd;
    fields are AND'd. Bookability and Demo today are never part of the state.

    Attributes:
        text: Free-text query.
        text_synonyms: Extra words the LLM supplies for the text.
        destinations: Destination names (OR).
        continents: Continent names (OR).
        date_from: Window start (inclusive); may be set without `date_to`.
        date_to: Window end (inclusive); may be set without `date_from`.
        date_mode: `fit` (whole departure inside the window) or `start`.
        min_days: Minimum trip length in days.
        max_days: Maximum trip length in days.
        min_price: Minimum departure price in EUR.
        max_price: Maximum departure price in EUR.
        travelers: Group size; at least 1.
        travel_types: Travel types (OR).
        age: The user's age in years.
        max_physical: Highest acceptable physical rating.
        moods: Mood name to minimum score (ranking only).
        confirmed_only: Only confirmed departures.
        private_room: Only departures with a bookable private room.
        sort: Explicit ordering; `None` means default ranking.
    """

    model_config = ConfigDict(extra="forbid")

    text: str | None = None
    text_synonyms: list[str] = Field(default_factory=list)
    destinations: list[str] = Field(default_factory=list)
    continents: list[str] = Field(default_factory=list)
    date_from: date | None = None
    date_to: date | None = None
    date_mode: DateMode = DateMode.FIT
    min_days: int | None = None
    max_days: int | None = None
    min_price: int | None = None
    max_price: int | None = None
    travelers: int | None = Field(default=None, ge=1)
    travel_types: list[str] = Field(default_factory=list)
    age: StrictInt | None = None
    max_physical: PhysicalRating | None = None
    moods: dict[str, int] = Field(default_factory=dict)
    confirmed_only: bool | None = None
    private_room: bool | None = None
    sort: Sort | None = None

    @model_validator(mode="after")
    def _check(self) -> Self:
        if self.date_from and self.date_to and self.date_from > self.date_to:
            raise ValueError(
                f"date_from must not be after date_to ({self.date_from} > "
                f"{self.date_to}). Move date_from earlier or date_to later, "
                "or clear one of them."
            )
        if (
            self.min_days is not None
            and self.max_days is not None
            and self.min_days > self.max_days
        ):
            raise ValueError(
                f"min_days must not exceed max_days ({self.min_days} > "
                f"{self.max_days}). Lower min_days or raise max_days, or clear "
                "one of them."
            )
        if (
            self.min_price is not None
            and self.max_price is not None
            and self.min_price > self.max_price
        ):
            raise ValueError(
                f"min_price must not exceed max_price ({self.min_price} > "
                f"{self.max_price}). Lower min_price or raise max_price, or "
                "clear one of them."
            )
        return self

    def check_against(self, catalog: Catalog) -> None:
        """Reject destinations, continents, travel types and moods not in `catalog`.

        A place with no trips that `NEARBY_BY_UNOFFERED_PLACE` names is a valid
        destination (ADR-0020): it matches nothing and relaxation offers the
        destinations near it.

        Args:
            catalog: The catalog whose values are valid.

        Raises:
            ValueError: A value is unknown; the message lists the valid options.
        """
        trips = catalog.trips
        _check_known(
            "destination",
            self.destinations,
            {t.destination for t in trips} | set(NEARBY_BY_UNOFFERED_PLACE),
        )
        _check_known("continent", self.continents, {t.continent for t in trips})
        _check_known(
            "travel type",
            self.travel_types,
            {tt for t in trips for tt in t.travel_types},
        )
        _check_known("mood", list(self.moods), {m for t in trips for m in t.moods})
