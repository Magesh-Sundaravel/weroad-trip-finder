import json
from functools import lru_cache
from pathlib import Path

from config import get_settings
from pydantic import BaseModel, ConfigDict, TypeAdapter, ValidationError

from catalog.continents import CONTINENT_BY_DESTINATION
from catalog.models import Departure, Faq, Trip


class CatalogError(Exception):
    """Raised when the source data is missing, malformed or inconsistent."""


class Catalog(BaseModel):
    """Read-only set of trips and FAQs, with lookups by id."""

    model_config = ConfigDict(frozen=True)

    trips: tuple[Trip, ...]
    faqs: tuple[Faq, ...]

    def get_trip(self, trip_id: int) -> Trip | None:
        """Return the trip with this id, or None."""
        return next((t for t in self.trips if t.id == trip_id), None)

    def get_departure(self, departure_id: str) -> Departure | None:
        """Return the departure with this id (never looked up by date), or None."""
        for trip in self.trips:
            for departure in trip.departures:
                if departure.id == departure_id:
                    return departure
        return None

    def get_trip_for_departure(self, departure_id: str) -> Trip | None:
        """Return the trip owning this departure id, or None."""
        return next(
            (t for t in self.trips if any(d.id == departure_id for d in t.departures)),
            None,
        )


def _read_array(path: Path, key: str) -> list[object]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        array = data[key]
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise CatalogError(f"Cannot read '{key}' from {path}: {exc!r}") from exc
    if not isinstance(array, list):
        raise CatalogError(f"'{key}' in {path} is not a list")
    return array


def _parse[T](model: type[T], items: list[object], path: Path) -> tuple[T, ...]:
    try:
        return tuple(TypeAdapter(list[model]).validate_python(items))
    except ValidationError as exc:
        raise CatalogError(f"Invalid data in {path}: {exc}") from exc


def _fill_continents(items: list[object], path: Path) -> list[object]:
    """Fill null continents from the destination map; keep the file's own value."""
    filled: list[object] = []
    for item in items:
        if isinstance(item, dict) and item.get("continent") is None:
            destination = item.get("destination")
            if destination not in CONTINENT_BY_DESTINATION:
                raise CatalogError(
                    f"No continent for destination {destination!r} in {path}"
                )
            item = item | {"continent": CONTINENT_BY_DESTINATION[destination]}
        filled.append(item)
    return filled


def _check_trips(trips: tuple[Trip, ...]) -> None:
    seen: set[str] = set()
    for trip in trips:
        for dep in trip.departures:
            if dep.id in seen:
                raise CatalogError(f"Duplicate departure id {dep.id!r}")
            seen.add(dep.id)
            days = (dep.end_date - dep.start_date).days + 1
            if days != trip.number_of_days:
                raise CatalogError(
                    f"Departure {dep.id!r} of trip {trip.id} spans {days} days, "
                    f"trip says {trip.number_of_days}"
                )
            if dep.seats_left < 0:
                raise CatalogError(
                    f"Departure {dep.id!r} of trip {trip.id} has negative "
                    f"seats_left ({dep.seats_left})"
                )


def load_catalog(data_dir: Path) -> Catalog:
    """Load and validate the catalog from `trips.json` and `faqs.json`.

    Reads the top-level `travels` and `faqs` arrays by key and ignores `notes`.

    Args:
        data_dir: Folder holding `trips.json` and `faqs.json`.

    Returns:
        The validated, read-only catalog.

    Raises:
        CatalogError: If a file is unreadable, a value is invalid, a departure
            id is duplicated, a departure's length differs from the trip's
            `numberOfDays`, `seats_left` is negative, or a trip with a null
            continent has a destination missing from the continent map.
    """
    trips_path = data_dir / "trips.json"
    faqs_path = data_dir / "faqs.json"
    raw_trips = _fill_continents(_read_array(trips_path, "travels"), trips_path)
    trips = _parse(Trip, raw_trips, trips_path)
    faqs = _parse(Faq, _read_array(faqs_path, "faqs"), faqs_path)
    _check_trips(trips)
    return Catalog(trips=trips, faqs=faqs)


@lru_cache
def get_catalog() -> Catalog:
    """Return the catalog loaded once from the configured data directory."""
    return load_catalog(get_settings().data_dir)
