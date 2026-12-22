"""`update_search_state`: apply a Patch, re-validate, search (ADR-0008).

Non-strict (ADR-0009): the Patch has too many optional fields for the API's
strict-schema limits. The schema still lists the enums; code re-validates.
"""

from collections.abc import Iterable
from datetime import date
from functools import partial
from typing import Any, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictInt,
    ValidationError,
    create_model,
)
from pydantic.json_schema import SkipJsonSchema

from agent import vocab
from agent.context import ToolOutcome, TurnContext
from agent.summary import ResultsSummary, summarize
from agent.tools.base import Tool
from catalog import Catalog, PhysicalRating
from search import DateMode, SearchState, Sort, search

REJECTED = "Patch rejected; the state is unchanged. "
SET_CLEAR_ONLY = (
    "Fields to replace with a value. A list replaces the whole list. "
    "Never null or []: to unset a field use clear."
)
SET_NULL_UNSETS = (
    "Fields to replace. A list replaces the whole list; null or [] unsets the field."
)
CLEAR_ONLY = "The only way to unset a field: names of fields to reset."
CLEAR_ALSO = "Fields to reset to unset."


def _literal(values: Iterable[Any]) -> Any:
    return Literal[tuple(values)]  # type: ignore[valid-type]


def _build_args_model(
    catalog: Catalog, clear_only: bool, unoffered: bool = False
) -> type[BaseModel]:
    """Build the Patch args model, with enums from the catalog.

    `clear_only` (prompt v4+) drops null from the `set` schema: `clear` is
    the only way to unset a field. Otherwise null in `set` unsets it.
    `unoffered` (prompt v10+) adds the places with no trips to the destination
    enum (ADR-0020).
    """

    def optional(type_: Any) -> Any:
        return type_ | SkipJsonSchema[None] if clear_only else type_ | None

    destination_names = vocab.destinations(catalog)
    if unoffered:
        destination_names = sorted([*destination_names, *vocab.unoffered_places()])
    destination_list = list[_literal(destination_names)]
    continent_list = list[_literal(vocab.continents(catalog))]
    travel_type_list = list[_literal(vocab.travel_types(catalog))]

    levels = _literal(vocab.MOOD_LEVELS)
    moods_model = create_model(
        "Moods",
        __config__=ConfigDict(extra="forbid"),
        **{mood: (levels, None) for mood in vocab.moods(catalog)},
    )

    class SetFields(BaseModel):
        model_config = ConfigDict(extra="forbid")

        text: optional(str) = None
        text_synonyms: list[str] | SkipJsonSchema[None] = None
        destinations: destination_list | SkipJsonSchema[None] = None
        continents: continent_list | SkipJsonSchema[None] = None
        travel_types: travel_type_list | SkipJsonSchema[None] = None
        date_from: optional(date) = None
        date_to: optional(date) = None
        date_mode: _literal(m.value for m in DateMode) = DateMode.FIT.value
        min_days: optional(int) = None
        max_days: optional(int) = None
        min_price: optional(int) = None
        max_price: optional(int) = None
        travelers: optional(int) = None
        age: optional(StrictInt) = None
        max_physical: optional(_literal(r.value for r in PhysicalRating)) = None
        confirmed_only: optional(bool) = None
        private_room: optional(bool) = None
        sort: optional(_literal(s.value for s in Sort)) = None
        moods: moods_model = Field(
            default_factory=moods_model,
            description="Mood → Mood level. Replaces all moods, so include "
            "the ones to keep.",
        )

    class ListFields(BaseModel):
        model_config = ConfigDict(extra="forbid")

        continents: continent_list = Field(default_factory=list)
        destinations: destination_list = Field(default_factory=list)
        text_synonyms: list[str] = Field(default_factory=list)
        travel_types: travel_type_list = Field(default_factory=list)

    class UpdateSearchStateArgs(BaseModel):
        """Change the user's search with a Patch, then search.

        Use when: the user's message changes what they are looking for. Put ALL
        the changes from the message in ONE Patch; the search runs automatically
        after a valid Patch and its results come back in the tool result. An
        empty Patch {} searches the current state again ("what have you got?").
        Don't use when: the user asks a practical question (use answer_faq) or
        about one trip's details (use get_trip_details). Returns the new state
        and a summary of the matching trips, or an error naming the problem and
        the fix (the state is then unchanged; fix the Patch and retry).
        """

        model_config = ConfigDict(extra="forbid")

        set: SetFields = Field(
            default_factory=SetFields,
            description=SET_CLEAR_ONLY if clear_only else SET_NULL_UNSETS,
        )
        add: ListFields = Field(
            default_factory=ListFields, description="Values to add to list fields."
        )
        remove: ListFields = Field(
            default_factory=ListFields,
            description="Values to remove from list fields; each must be set.",
        )
        clear: list[_literal(sorted(SetFields.model_fields))] = Field(
            default_factory=list,
            description=CLEAR_ONLY if clear_only else CLEAR_ALSO,
        )

    return UpdateSearchStateArgs


class StateUpdated(BaseModel):
    """Tool result after a valid Patch: the new state and its results."""

    state: SearchState
    results: ResultsSummary


def _describe_errors(exc: ValidationError) -> str:
    return "; ".join(
        f"{'.'.join(str(p) for p in e['loc'])}: {e['msg']}"
        if e["loc"]
        else e["msg"].removeprefix("Value error, ")
        for e in exc.errors()
    )


def _check_still_list(op: str, field: str, value: Any) -> None:
    """Reject add/remove on a list field that `set` replaced with a non-list."""
    if not isinstance(value, list):
        raise ValueError(
            f"{op}.{field}: set.{field} made it {value!r}, not a list. "
            f"Set {field} to a list, or don't set it in the same Patch."
        )


def apply_patch(
    state: SearchState,
    patch: Any,
    catalog: Catalog,
    today: date,
    clear_only: bool = False,
) -> SearchState:
    """Merge a validated Patch into `state` and re-validate the whole result.

    Args:
        state: The current validated state.
        patch: The validated args of the tool call.
        catalog: The catalog whose values are valid.
        today: Demo today; a date window may not end before it.
        clear_only: Reject null, [] and {} in `set` (prompt v4+); otherwise
            they unset the field.

    Returns:
        The new state.

    Raises:
        ValueError: The merged state is invalid; the message names the
            problem and, where it applies, the valid options.
    """
    # Only the fields the model sent.
    set_values = patch.set.model_dump(mode="json", exclude_unset=True)
    empty = [f for f, v in set_values.items() if v is None or v in ([], {})]
    if clear_only and empty:
        raise ValueError(
            "; ".join(
                f"set.{f} is {'null' if set_values[f] is None else 'empty'}; "
                f'to unset it use clear: {{"clear": ["{f}"]}}'
                for f in empty
            )
        )
    add_values = patch.add.model_dump(mode="json", exclude_unset=True)
    remove_values = patch.remove.model_dump(mode="json", exclude_unset=True)

    merged = state.model_dump(mode="json") | set_values
    if "moods" in set_values:
        merged["moods"] = {
            mood: vocab.MOOD_LEVELS[level]
            for mood, level in set_values["moods"].items()
        }
    for field, items in add_values.items():
        if not clear_only:
            _check_still_list("add", field, merged[field])
        merged[field] = merged[field] + [v for v in items if v not in merged[field]]
    for field, items in remove_values.items():
        if not clear_only:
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
    unset_a_date = any(f in patch.clear or f in set_values for f in dates)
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


def run(ctx: TurnContext, patch: Any, clear_only: bool = False) -> ToolOutcome:
    """Apply the Patch; on success search the new state, else keep the state."""
    try:
        ctx.state = apply_patch(
            ctx.state, patch, ctx.catalog, ctx.today, clear_only=clear_only
        )
    except ValueError as exc:
        return ToolOutcome(f"{REJECTED}{exc}", is_error=True)
    found = search(
        ctx.state,
        ctx.catalog,
        ctx.today,
        text_scores=ctx.text_matcher(ctx.state),
    )
    result = summarize(found)
    return ToolOutcome(StateUpdated(state=ctx.state, results=result).model_dump_json())


def build(catalog: Catalog, clear_only: bool = False, unoffered: bool = False) -> Tool:
    """Build the tool; non-strict (ADR-0009).

    `clear_only`: see ADR-0014; `unoffered`: see ADR-0020.
    """
    return Tool(
        name="update_search_state",
        args_model=_build_args_model(catalog, clear_only, unoffered),
        handler=partial(run, clear_only=clear_only),
        strict=False,
        invalid_prefix=REJECTED,
    )
