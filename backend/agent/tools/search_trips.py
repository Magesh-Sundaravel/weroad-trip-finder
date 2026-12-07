"""`search_trips`: search the current validated state (ADR-0008).

It takes no state from the model, so the searched state can't drift from
the one returned.
"""

from typing import Any

from agent.context import ToolOutcome, TurnContext
from agent.summary import summarize
from agent.tools.base import Tool
from catalog import Catalog
from search import search


def input_schema(catalog: Catalog) -> dict[str, Any]:
    """Return the empty input schema: the tool takes no arguments."""
    return {"type": "object", "properties": {}, "additionalProperties": False}


def run(ctx: TurnContext, args: dict[str, Any]) -> ToolOutcome:
    """Search `ctx.state`, ignoring any arguments, and return the summary."""
    return ToolOutcome(
        summarize(search(ctx.state, ctx.catalog, ctx.today)).model_dump_json()
    )


TOOL = Tool(
    name="search_trips",
    description=(
        "Search the user's current state without changing it and return a "
        "summary of the matching trips. Use it when the user wants results but "
        'asks for no change ("what have you got?").'
    ),
    strict=True,
    input_schema=input_schema,
    run=run,
)
