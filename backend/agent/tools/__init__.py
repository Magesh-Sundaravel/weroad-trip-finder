"""Tool registry.

To add a tool, write a module exposing a `Tool` and list it in TOOLS.
"""

from typing import Any

from agent.context import ToolOutcome, TurnContext
from agent.tools import (
    answer_faq,
    get_trip_details,
    search_trips,
    update_search_state,
)
from agent.tools.base import Tool
from catalog import Catalog

TOOLS: tuple[Tool, ...] = (
    update_search_state.TOOL,
    search_trips.TOOL,
    get_trip_details.TOOL,
    answer_faq.TOOL,
)

_BY_NAME = {t.name: t for t in TOOLS}


def tool_params(catalog: Catalog) -> list[dict[str, Any]]:
    """Return the tool definitions for the API request, in registry order."""
    return [t.param(catalog) for t in TOOLS]


def run_tool(ctx: TurnContext, name: str, args: dict[str, Any]) -> ToolOutcome:
    """Run the named tool; an unknown name is an error outcome, not an exception."""
    tool = _BY_NAME.get(name)
    if tool is None:
        return ToolOutcome(
            f"Unknown tool: {name}. Valid: {', '.join(sorted(_BY_NAME))}",
            is_error=True,
        )
    return tool.run(ctx, args)


__all__ = ["TOOLS", "Tool", "run_tool", "tool_params"]
