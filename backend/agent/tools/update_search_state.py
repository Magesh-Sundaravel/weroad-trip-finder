"""`update_search_state`: apply a Patch, re-validate, search (ADR-0008).

Non-strict (ADR-0009): the Patch has too many optional fields for the API's
strict-schema limits. The schema still lists the enums; code re-validates.
"""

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


def _enum_list(values: list[str]) -> dict[str, Any]:
    return {"type": "array", "items": {"type": "string", "enum": values}}


def _nullable_enum(values: list[str]) -> dict[str, Any]:
    return {"type": ["string", "null"], "enum": [*values, None]}


def _set_properties(catalog: Catalog) -> dict[str, Any]:
    """Settable SearchState fields; moods are left to a later ticket (#22)."""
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
    }


def input_schema(catalog: Catalog) -> dict[str, Any]:
    """Return the Patch schema, with enums from the catalog."""
    return {
        "type": "object",
        "properties": {
            "set": {
                "type": "object",
                "description": "Fields to replace. A list replaces the whole "
                "list; null or [] unsets the field.",
                "properties": _set_properties(catalog),
                "additionalProperties": False,
            },
        },
        "additionalProperties": False,
    }


class Patch(BaseModel):
    """A Patch as the model sends it. Only `set` exists for now."""

    model_config = ConfigDict(extra="forbid")

    set: dict[str, Any] = {}


class StateUpdated(BaseModel):
    """Tool result after a valid Patch: the new state and its results."""

    state: SearchState
    results: ResultsSummary


def _problem(exc: ValidationError) -> str:
    return "; ".join(
        f"{'.'.join(str(p) for p in e['loc']) or 'state'}: {e['msg']}"
        for e in exc.errors()
    )


def apply_patch(
    state: SearchState, args: dict[str, Any], catalog: Catalog
) -> SearchState:
    """Merge a Patch into `state` and re-validate the whole result.

    Args:
        state: The current validated state.
        args: The tool input.
        catalog: The catalog whose values are valid.

    Returns:
        The new state.

    Raises:
        ValueError: The Patch or the merged state is invalid; the message
            names the problem and, where it applies, the valid options.
    """
    try:
        patch = Patch.model_validate(args)
    except ValidationError as exc:
        raise ValueError(f"{_problem(exc)}. Valid operations: set") from exc
    settable = _set_properties(catalog)
    unknown = sorted(set(patch.set) - set(settable))
    if unknown:
        raise ValueError(
            f"Unknown field in set: {', '.join(unknown)}. "
            f"Valid: {', '.join(sorted(settable))}"
        )
    try:
        new = SearchState.model_validate(state.model_dump(mode="json") | patch.set)
    except ValidationError as exc:
        raise ValueError(_problem(exc)) from exc
    new.check_against(catalog)
    return new


def run(ctx: TurnContext, args: dict[str, Any]) -> ToolOutcome:
    """Apply the Patch; on success search the new state, else keep the state."""
    try:
        ctx.state = apply_patch(ctx.state, args, ctx.catalog)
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
