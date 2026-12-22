from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import date

from catalog import Catalog, Departure, Trip
from catalog.continents import nearby_destinations
from search.hits import scored_hits
from search.ranking import sorted_order
from search.results import Alternative, ClosestTrip, Constraint, Removable, TripHit
from search.state import SearchState

MAX_ALTERNATIVES = 2
HITS_PER_ALTERNATIVE = 3
MAX_CLOSEST = 3

# The SearchState fields each constraint owns.
_FIELDS: dict[Constraint, tuple[str, ...]] = {
    Constraint.DATES: ("date_from", "date_to"),
    Constraint.BUDGET: ("min_price", "max_price"),
    Constraint.DURATION: ("min_days", "max_days"),
    Constraint.TEXT: ("text", "text_synonyms"),
    Constraint.TRAVEL_TYPES: ("travel_types",),
    Constraint.DESTINATION: ("destinations",),
    Constraint.CONTINENT: ("continents",),
}

_Distance = Callable[[Trip, Departure, SearchState], int]


@dataclass(frozen=True)
class _Candidate:
    """A relaxable constraint: how to drop it, name it and rank its alternative.

    `drop` builds the relaxed state from the state and catalog (None when the
    candidate cannot be relaxed).
    `distance` is set for candidates that define their own ranking (lower is
    nearer to the dropped constraint); such rankings ignore `sort`.
    """

    constraint: Constraint
    name: str
    drop: Callable[[SearchState, Catalog], SearchState | None]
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


def _dates_value(s: SearchState) -> str:
    if s.date_from and s.date_to:
        return f"{s.date_from} to {s.date_to}"
    return f"from {s.date_from}" if s.date_from else f"until {s.date_to}"


def _budget_value(s: SearchState) -> str:
    if s.min_price is not None and s.max_price is not None:
        return f"€{s.min_price:,} to €{s.max_price:,}"
    return (
        f"from €{s.min_price:,}"
        if s.min_price is not None
        else f"under €{s.max_price:,}"
    )


def _duration_value(s: SearchState) -> str:
    if s.min_days is not None and s.max_days is not None:
        return f"{s.min_days} to {s.max_days} days"
    if s.min_days is not None:
        return f"at least {s.min_days} days"
    return f"up to {s.max_days} days"


def _clear(**fields: object) -> Callable[[SearchState, Catalog], SearchState]:
    def drop(state: SearchState, catalog: Catalog) -> SearchState:
        return state.model_copy(update=fields)

    return drop


def _drop_destination(state: SearchState, catalog: Catalog) -> SearchState | None:
    """Clear destinations but keep their continents (within any continent filter).

    A place with no trips (ADR-0020) has no continent in the catalog: it is
    replaced by the offered destinations near it (a region or continent),
    inside any continent filter.
    """
    nearby = nearby_destinations(state.destinations)
    if nearby:
        offered = {t.destination: t.continent for t in catalog.trips}
        wanted = {*nearby, *(d for d in state.destinations if d in offered)}
        destinations = sorted(
            d
            for d in wanted
            if d in offered and (not state.continents or offered[d] in state.continents)
        )
        if not destinations:
            return None
        return state.model_copy(update={"destinations": destinations})
    continents = {
        t.continent for t in catalog.trips if t.destination in state.destinations
    }
    if state.continents:
        continents &= set(state.continents)
    if not continents:
        return None
    return state.model_copy(
        update={"destinations": [], "continents": sorted(continents)}
    )


# Priority order (ADR-0004); all 7 are offered as alternatives (ADR-0023).
# The last four have no `distance`: they rank by `sort`/default.
_CANDIDATES: tuple[_Candidate, ...] = (
    _Candidate(
        Constraint.DATES,
        "dates",
        _clear(date_from=None, date_to=None),
        lambda s: s.date_from is not None or s.date_to is not None,
        _dates_value,
        _date_distance,
    ),
    _Candidate(
        Constraint.BUDGET,
        "budget",
        _clear(min_price=None, max_price=None),
        lambda s: s.min_price is not None or s.max_price is not None,
        _budget_value,
        lambda t, d, s: _gap(d.price_eur, s.min_price, s.max_price),
    ),
    _Candidate(
        Constraint.DURATION,
        "duration",
        _clear(min_days=None, max_days=None),
        lambda s: s.min_days is not None or s.max_days is not None,
        _duration_value,
        lambda t, d, s: _gap(t.number_of_days, s.min_days, s.max_days),
    ),
    _Candidate(
        Constraint.TEXT,
        "search words",
        _clear(text=None, text_synonyms=[]),
        lambda s: bool(s.text),
        lambda s: str(s.text),
    ),
    _Candidate(
        Constraint.TRAVEL_TYPES,
        "travel types",
        _clear(travel_types=[]),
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
        _clear(continents=[]),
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
    text_scores: Mapping[int, float] | None,
) -> list[TripHit]:
    hits = scored_hits(relaxed, catalog, today, text_scores)
    distance = candidate.distance
    if distance is None:
        return sorted_order(hits, state.sort)
    scored = []
    for hit in hits:
        trip = hit.trip
        ordered = sorted(
            hit.departures,
            key=lambda d: (distance(trip, d, state), d.start_date, d.id),
        )
        key = (distance(trip, ordered[0], state), ordered[0].start_date, trip.id)
        scored.append((key, TripHit(trip=trip, departures=tuple(ordered))))
    return [hit for _, hit in sorted(scored, key=lambda s: s[0])]


def relax(
    state: SearchState,
    catalog: Catalog,
    today: date,
    text_scores: Mapping[int, float] | None = None,
) -> tuple[Alternative, ...]:
    """Return up to 2 alternatives, each dropping exactly one constraint.

    Call only when the strict search is empty. Candidates run in priority
    order; unset ones are skipped; a candidate with no results, or whose full
    set of trip ids equals an already kept alternative's, is skipped; the first
    2 kept are returned. Rule 1 and every non-relaxable field stay applied,
    because the relaxed state only clears the candidate's own fields.

    Args:
        state: The strict search state.
        catalog: The catalog to search.
        today: Demo today.
        text_scores: See `search()`.

    Returns:
        Alternatives in priority order, each with up to 3 hits.
    """
    active = [c for c in _CANDIDATES if c.is_set(state)]
    alternatives: list[Alternative] = []
    seen: set[frozenset[int]] = set()
    for candidate in active:
        relaxed = candidate.drop(state, catalog)
        if relaxed is None:
            continue
        hits = _ranked_hits(candidate, relaxed, state, catalog, today, text_scores)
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


def _keep_only(state: SearchState, kept: Constraint | None) -> SearchState:
    """Unset every relaxable constraint except `kept`; the hard filters stay."""
    unset = SearchState()
    return state.model_copy(
        update={
            field: getattr(unset, field)
            for constraint, fields in _FIELDS.items()
            if constraint is not kept
            for field in fields
        }
    )


def closest_trips(
    state: SearchState,
    catalog: Catalog,
    today: date,
    text_scores: Mapping[int, float] | None = None,
) -> tuple[ClosestTrip, ...]:
    """Return up to 3 trips that miss the fewest relaxable constraints (ADR-0023).

    Call only when the strict search and `relax` are both empty. Rule 1 and the
    hard filters (travelers, age, effort, confirmed, private room) stay applied.
    Order: fewest missed constraints, then the asked destination, then one near
    it, then distance to the dates, budget and duration, then earliest start.

    Args:
        state: The strict search state.
        catalog: The catalog to search.
        today: Demo today.
        text_scores: See `search()`.

    Returns:
        Closest trips, best first; empty when no constraint is set or the hard
        filters alone exclude everything.
    """

    def passing(relaxed: SearchState) -> set[tuple[int, str]]:
        hits = scored_hits(relaxed, catalog, today, text_scores)
        return {(h.trip.id, d.id) for h in hits for d in h.departures}

    active = [c for c in _CANDIDATES if c.is_set(state)]
    if not active:
        return ()
    passed = {c: passing(_keep_only(state, c.constraint)) for c in active}
    area = _drop_destination(_keep_only(state, Constraint.DESTINATION), catalog)
    near = passing(area) if area else set()

    def missed(trip: Trip, departure: Departure) -> tuple[_Candidate, ...]:
        return tuple(c for c in active if (trip.id, departure.id) not in passed[c])

    def key(trip: Trip, departure: Departure) -> tuple:
        misses = missed(trip, departure)
        place = 0
        if any(c.constraint is Constraint.DESTINATION for c in misses):
            place = 1 if (trip.id, departure.id) in near else 2
        gaps = [c.distance(trip, departure, state) for c in active if c.distance]
        return (
            len(misses),
            place,
            *gaps,
            departure.start_date,
            trip.id,
            departure.id,
        )

    ranked = []
    for hit in scored_hits(_keep_only(state, None), catalog, today):
        trip = hit.trip
        ordered = sorted(hit.departures, key=lambda d: key(trip, d))
        misses = missed(trip, ordered[0])
        same = tuple(d for d in ordered if missed(trip, d) == misses)
        closest = ClosestTrip(
            hit=TripHit(trip=trip, departures=same),
            missed=tuple(c.constraint for c in misses),
            label=f"Doesn't match: {', '.join(c.name for c in misses)}",
        )
        ranked.append((key(trip, ordered[0]), closest))
    ranked.sort(key=lambda r: r[0])
    return tuple(closest for _, closest in ranked[:MAX_CLOSEST])


def set_constraints(state: SearchState) -> tuple[Removable, ...]:
    """Return every set constraint a user could remove, in suggestion order.

    Relaxable constraints in priority order, then age, max_physical,
    confirmed_only and private_room.

    Args:
        state: The search state.

    Returns:
        Constraint names.
    """
    relaxable = [Removable(c.constraint) for c in _CANDIDATES if c.is_set(state)]
    others = [
        name
        for name, is_set in (
            (Removable.AGE, state.age is not None),
            (Removable.MAX_PHYSICAL, state.max_physical is not None),
            (Removable.CONFIRMED_ONLY, bool(state.confirmed_only)),
            (Removable.PRIVATE_ROOM, bool(state.private_room)),
        )
        if is_set
    ]
    return tuple(relaxable + others)
