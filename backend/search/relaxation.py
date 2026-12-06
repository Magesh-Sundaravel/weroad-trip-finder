from collections.abc import Callable
from dataclasses import dataclass
from datetime import date

from catalog import Catalog, Departure, Trip
from search.filters import matching_departures
from search.ranking import match_score, sorted_order
from search.results import Alternative, Constraint, TripHit
from search.state import SearchState
from search.text import search_terms, text_score

MAX_ALTERNATIVES = 2
HITS_PER_ALTERNATIVE = 3

_Distance = Callable[[Trip, Departure, SearchState], int]


@dataclass(frozen=True)
class _Candidate:
    """A relaxable constraint: how to drop it, name it and rank its alternative.

    `drop` is the state fields to clear, or a function building them from the
    state and catalog (returning None when the candidate cannot be relaxed).
    `distance` is set for candidates that define their own ranking (lower is
    nearer to the dropped constraint); such rankings ignore `sort`.
    """

    constraint: Constraint
    name: str
    drop: dict[str, object] | Callable[[SearchState, Catalog], dict | None]
    is_set: Callable[[SearchState], bool]
    value: Callable[[SearchState], str]
    distance: _Distance | None = None


def _gap(value: int, low: int | None, high: int | None) -> int:
    over = max(0, value - high) if high is not None else 0
    under = max(0, low - value) if low is not None else 0
    return over + under


def _date_distance(trip: Trip, departure: Departure, state: SearchState) -> int:
    start = departure.start_date
    if state.date_from and start < state.date_from:
        return (state.date_from - start).days
    if state.date_to and start > state.date_to:
        return (start - state.date_to).days
    return 0


def _price_distance(trip: Trip, departure: Departure, state: SearchState) -> int:
    return _gap(departure.price_eur, state.min_price, state.max_price)


def _days_distance(trip: Trip, departure: Departure, state: SearchState) -> int:
    return _gap(trip.number_of_days, state.min_days, state.max_days)


def _dates_value(s: SearchState) -> str:
    if s.date_from and s.date_to:
        return f"{s.date_from} to {s.date_to}"
    return f"from {s.date_from}" if s.date_from else f"until {s.date_to}"


def _budget_value(s: SearchState) -> str:
    if s.min_price is not None and s.max_price is not None:
        return f"€{s.min_price} to €{s.max_price}"
    return (
        f"from €{s.min_price}" if s.min_price is not None else f"under €{s.max_price}"
    )


def _duration_value(s: SearchState) -> str:
    if s.min_days is not None and s.max_days is not None:
        return f"{s.min_days} to {s.max_days} days"
    if s.min_days is not None:
        return f"at least {s.min_days} days"
    return f"up to {s.max_days} days"


def _drop_destination(state: SearchState, catalog: Catalog) -> dict | None:
    """Clear destinations but keep their continents (within any continent filter)."""
    continents = {
        t.continent for t in catalog.trips if t.destination in state.destinations
    }
    if state.continents:
        continents &= set(state.continents)
    if not continents:
        return None
    return {"destinations": [], "continents": sorted(continents)}


# Priority order (ADR-0004), all 7 constraints so `kept` and labels are complete.
# The last four have no `distance`: they rank by `sort`/default.
_CANDIDATES: tuple[_Candidate, ...] = (
    _Candidate(
        Constraint.DATES,
        "dates",
        {"date_from": None, "date_to": None},
        lambda s: s.date_from is not None or s.date_to is not None,
        _dates_value,
        _date_distance,
    ),
    _Candidate(
        Constraint.BUDGET,
        "budget",
        {"min_price": None, "max_price": None},
        lambda s: s.min_price is not None or s.max_price is not None,
        _budget_value,
        _price_distance,
    ),
    _Candidate(
        Constraint.DURATION,
        "duration",
        {"min_days": None, "max_days": None},
        lambda s: s.min_days is not None or s.max_days is not None,
        _duration_value,
        _days_distance,
    ),
    _Candidate(
        Constraint.TEXT,
        "text",
        {"text": None, "text_synonyms": []},
        lambda s: bool(s.text),
        lambda s: str(s.text),
    ),
    _Candidate(
        Constraint.TRAVEL_TYPES,
        "travel types",
        {"travel_types": []},
        lambda s: bool(s.travel_types),
        lambda s: " or ".join(s.travel_types),
    ),
    _Candidate(
        Constraint.DESTINATION,
        "destination",
        _drop_destination,
        lambda s: bool(s.destinations),
        lambda s: " or ".join(s.destinations),
    ),
    _Candidate(
        Constraint.CONTINENT,
        "continent",
        {"continents": []},
        lambda s: bool(s.continents),
        lambda s: " or ".join(s.continents),
    ),
)


def _label(candidate: _Candidate, kept: list[_Candidate], state: SearchState) -> str:
    if not kept:
        return f"Change {candidate.name}"
    values = ", ".join(c.value(state) for c in kept)
    return f"Keep {values}, change {candidate.name}"


def _ranked_hits(
    candidate: _Candidate,
    relaxed: SearchState,
    state: SearchState,
    catalog: Catalog,
    today: date,
) -> list[TripHit]:
    terms = search_terms(relaxed)
    distance = candidate.distance
    if distance is None:
        hits = []
        for trip in catalog.trips:
            deps = matching_departures(trip, relaxed, today)
            trip_text = text_score(trip, terms)
            if deps and not (terms and not trip_text):
                score = match_score(trip, relaxed, trip_text)
                hits.append(TripHit(trip=trip, departures=tuple(deps), score=score))
        return sorted_order(hits, state.sort)
    scored = []
    for trip in catalog.trips:
        deps = matching_departures(trip, relaxed, today)
        if not deps or (terms and not text_score(trip, terms)):
            continue
        ordered = sorted(
            deps, key=lambda d: (distance(trip, d, state), d.start_date, d.id)
        )
        key = (distance(trip, ordered[0], state), ordered[0].start_date, trip.id)
        scored.append((key, TripHit(trip=trip, departures=tuple(ordered))))
    return [hit for _, hit in sorted(scored, key=lambda s: s[0])]


def relax(state: SearchState, catalog: Catalog, today: date) -> tuple[Alternative, ...]:
    """Return up to 2 alternatives, each dropping exactly one constraint.

    Call only when the strict search is empty. Candidates run in priority
    order; unset ones are skipped; a candidate with no results, or whose full
    set of trip ids equals an already kept alternative's, is skipped; the first
    2 kept are returned. Rule 1
    and every non-relaxable field stay applied, because the relaxed state only
    clears the candidate's own fields.

    Args:
        state: The strict search state.
        catalog: The catalog to search.
        today: Demo today.

    Returns:
        Alternatives in priority order, each with up to 3 hits.
    """
    active = [c for c in _CANDIDATES if c.is_set(state)]
    alternatives: list[Alternative] = []
    seen: set[frozenset[int]] = set()
    for candidate in active:
        drop = candidate.drop
        update = drop(state, catalog) if callable(drop) else drop
        if update is None:
            continue
        relaxed = state.model_copy(update=update)
        hits = _ranked_hits(candidate, relaxed, state, catalog, today)
        trip_ids = frozenset(h.trip.id for h in hits)
        if not hits or trip_ids in seen:
            continue
        seen.add(trip_ids)
        kept = [c for c in active if c is not candidate]
        alternatives.append(
            Alternative(
                relaxed=candidate.constraint,
                kept=tuple(c.constraint for c in kept),
                label=_label(candidate, kept, state),
                hits=tuple(hits[:HITS_PER_ALTERNATIVE]),
            )
        )
        if len(alternatives) == MAX_ALTERNATIVES:
            break
    return tuple(alternatives)


def set_constraints(state: SearchState) -> tuple[str, ...]:
    """Return every set constraint a user could remove, in suggestion order.

    Relaxable constraints in priority order, then age, max_physical,
    confirmed_only and private_room.

    Args:
        state: The search state.

    Returns:
        Constraint names.
    """
    relaxable = [str(c.constraint) for c in _CANDIDATES if c.is_set(state)]
    others = [
        name
        for name, is_set in (
            ("age", state.age is not None),
            ("max_physical", state.max_physical is not None),
            ("confirmed_only", bool(state.confirmed_only)),
            ("private_room", bool(state.private_room)),
        )
        if is_set
    ]
    return tuple(relaxable + others)
