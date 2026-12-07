"""`update_search_state`: apply a Patch, re-validate, search (ADR-0008).

Non-strict (ADR-0009): the Patch has too many optional fields for the API's
strict-schema limits. The schema still lists the enums; code re-validates.
"""

from collections.abc import Iterable
from datetime import date
from typing import Any

from pydantic import BaseModel, ConfigDict, ValidationError

from agent import vocab
from agent.context import ToolOutcome, TurnContext
from agent.summary import ResultsSummary, summarize
from agent.tools.base import Tool
from catalog import Catalog, PhysicalRating
from search import DateMode, SearchState, Sort, search

_NULLABLE_INT = {"type": ["integer", "null"]}
_NULLABLE_BOOL = {"type": ["boolean", "null"]}
_NULLABLE_DATE = {"type": ["string", "null"], "format": "date"}

# Fields that `add` and `remove` apply to.
LIST_FIELDS = ("continents", "destinations", "text_synonyms", "travel_types")


def _enum_list(values: list[str]) -> dict[str, Any]:
    return {"type": "array", "items": {"type": "string", "enum": values}}


def _nullable_enum(values: list[str]) -> dict[str, Any]:
    return {"type": ["string", "null"], "enum": [*values, None]}


def _set_properties(catalog: Catalog) -> dict[str, Any]:
    """Settable SearchState fields; moods are given as mood → Mood level."""
    return {
        "text": {"type": ["string", "null"]},
        "text_synonyms": {"type": "array", "items": {"type": "string"}},
        "destinations": _enum_list(vocab.destinations(catalog)),
        "continents": _enum_list(vocab.continents(catalog)),
        "travel_types": _enum_list(vocab.travel_types(catalog)),
        "date_from": _NULLABLE_DATE,
        "date_to": _NULLABLE_DATE,
        "date_mode": {"type": "string", "enum": [m.value for m in DateMode]},
        "min_days": _NULLABLE_INT,
        "max_days": _NULLABLE_INT,
        "min_price": _NULLABLE_INT,
        "max_price": _NULLABLE_INT,
        "travelers": _NULLABLE_INT,
        "age": _NULLABLE_INT,
        "max_physical": _nullable_enum([r.value for r in PhysicalRating]),
        "confirmed_only": _NULLABLE_BOOL,
        "private_room": _NULLABLE_BOOL,
        "sort": _nullable_enum([s.value for s in Sort]),
        "moods": {
            "type": "object",
            "description": "Mood → Mood level. Replaces all moods, so include "
            "the ones to keep.",
            "properties": {
                m: {"type": "string", "enum": list(vocab.MOOD_LEVELS)}
                for m in vocab.moods(catalog)
            },
            "additionalProperties": False,
        },
    }


def input_schema(catalog: Catalog) -> dict[str, Any]:
    """Return the Patch schema, with enums from the catalog."""
    settable = _set_properties(catalog)
    lists = {f: settable[f] for f in LIST_FIELDS}
    return {
        "type": "object",
        "properties": {
            "set": {
                "type": "object",
                "description": "Fields to replace. A list replaces the whole "
                "list; null or [] unsets the field.",
                "properties": settable,
                "additionalProperties": False,
            },
            "add": {
                "type": "object",
                "description": "Values to add to list fields.",
                "properties": lists,
                "additionalProperties": False,
            },
            "remove": {
                "type": "object",
                "description": "Values to remove from list fields; each must be set.",
                "properties": lists,
                "additionalProperties": False,
            },
            "clear": {
                "type": "array",
                "description": "Fields to reset to unset.",
                "items": {"type": "string", "enum": sorted(settable)},
            },
        },
        "additionalProperties": False,
    }


class Patch(BaseModel):
    """A Patch as the model sends it; applied set → add → remove → clear."""

    model_config = ConfigDict(extra="forbid")

    set: dict[str, Any] = {}
    add: dict[str, Any] = {}
    remove: dict[str, Any] = {}
    clear: list[str] = []


class StateUpdated(BaseModel):
    """Tool result after a valid Patch: the new state and its results."""

    state: SearchState
    results: ResultsSummary


def _describe_errors(exc: ValidationError) -> str:
    return "; ".join(
        f"{'.'.join(str(p) for p in e['loc']) or 'state'}: {e['msg']}"
        for e in exc.errors()
    )


def _mood_scores(moods: Any) -> dict[str, int]:
    levels = ", ".join(vocab.MOOD_LEVELS)
    if not isinstance(moods, dict):
        raise ValueError(f"set.moods must map a mood to a level. Valid: {levels}")
    bad = [
        str(v)
        for v in moods.values()
        if not (isinstance(v, str) and v in vocab.MOOD_LEVELS)
    ]
    if bad:
        raise ValueError(f"Unknown mood level: {', '.join(bad)}. Valid: {levels}")
    return {mood: vocab.MOOD_LEVELS[level] for mood, level in moods.items()}


def _check_known(op: str, fields: Iterable[str], settable: dict[str, Any]) -> None:
    unknown = sorted(set(fields) - set(settable))
    if unknown:
        raise ValueError(
            f"Unknown field in {op}: {', '.join(unknown)}. "
            f"Valid: {', '.join(sorted(settable))}"
        )


def _check_list_op(op: str, values: dict[str, Any]) -> None:
    unknown = sorted(set(values) - set(LIST_FIELDS))
    if unknown:
        raise ValueError(
            f"{op} applies only to list fields, not {', '.join(unknown)}. "
            f"Valid: {', '.join(LIST_FIELDS)}"
        )
    for field, items in values.items():
        if not isinstance(items, list):
            raise ValueError(f"{op}.{field} must be a list of values")


def _check_still_list(op: str, field: str, value: Any) -> None:
    """Reject add/remove on a list field that `set` replaced with a non-list."""
    if not isinstance(value, list):
        raise ValueError(
            f"{op}.{field}: set.{field} made it {value!r}, not a list. "
            f"Set {field} to a list, or don't set it in the same Patch."
        )


def apply_patch(
    state: SearchState, args: dict[str, Any], catalog: Catalog, today: date
) -> SearchState:
    """Merge a Patch into `state` and re-validate the whole result.

    Args:
        state: The current validated state.
        args: The tool input.
        catalog: The catalog whose values are valid.
        today: Demo today; a date window may not end before it.

    Returns:
        The new state.

    Raises:
        ValueError: The Patch or the merged state is invalid; the message
            names the problem and, where it applies, the valid options.
    """
    try:
        patch = Patch.model_validate(args)
    except ValidationError as exc:
        raise ValueError(
            f"{_describe_errors(exc)}. Valid operations: add, clear, remove, set"
        ) from exc
    settable = _set_properties(catalog)
    _check_known("set", patch.set, settable)
    _check_list_op("add", patch.add)
    _check_list_op("remove", patch.remove)
    _check_known("clear", patch.clear, settable)

    merged = state.model_dump(mode="json") | patch.set
    if "moods" in patch.set:
        merged["moods"] = _mood_scores(patch.set["moods"])
    for field, items in patch.add.items():
        _check_still_list("add", field, merged[field])
        merged[field] = merged[field] + [v for v in items if v not in merged[field]]
    for field, items in patch.remove.items():
        _check_still_list("remove", field, merged[field])
        missing = [str(v) for v in items if v not in merged[field]]
        if missing:
            raise ValueError(
                f"remove.{field}: {', '.join(missing)} is not set. "
                f"Current {field}: {', '.join(merged[field]) or 'none'}"
            )
        merged[field] = [v for v in merged[field] if v not in items]
    defaults = SearchState().model_dump(mode="json")
    for field in patch.clear:
        merged[field] = defaults[field]
    dates = ("date_from", "date_to")
    unset_a_date = any(f in patch.clear or f in patch.set for f in dates)
    if unset_a_date and all(merged[f] is None for f in dates):
        # The Patch removed the window; date_mode has no effect without one.
        merged["date_mode"] = defaults["date_mode"]

    try:
        new = SearchState.model_validate(merged)
    except ValidationError as exc:
        raise ValueError(_describe_errors(exc)) from exc
    new.check_against(catalog)
    if new.date_to and new.date_to < today:
        raise ValueError(
            f"The date window ends before Demo today ({today.isoformat()}): "
            f"date_to is {new.date_to.isoformat()}. Use dates on or after "
            f"{today.isoformat()}."
        )
    return new


def run(ctx: TurnContext, args: dict[str, Any]) -> ToolOutcome:
    """Apply the Patch; on success search the new state, else keep the state."""
    try:
        ctx.state = apply_patch(ctx.state, args, ctx.catalog, ctx.today)
    except ValueError as exc:
        return ToolOutcome(
            f"Patch rejected; the state is unchanged. {exc}", is_error=True
        )
    result = summarize(search(ctx.state, ctx.catalog, ctx.today))
    return ToolOutcome(StateUpdated(state=ctx.state, results=result).model_dump_json())


TOOL = Tool(
    name="update_search_state",
    description=(
        "Change the user's search with a Patch, then search. Use it whenever the "
        "user's message changes what they are looking for. Returns the new state "
        "and a summary of the matching trips, or an error naming the problem and "
        "the valid options (the state is then unchanged; fix the Patch and retry)."
    ),
    strict=False,
    input_schema=input_schema,
    run=run,
)
