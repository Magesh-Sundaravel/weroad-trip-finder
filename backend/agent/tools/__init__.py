"""Agent tools.

To add a tool, write a module with a `build(catalog)` returning a `Tool`
(args model + handler) and list it in `build_tools`.
"""

from typing import Any

from agent.context import ToolOutcome, TurnContext
from agent.tools import (
    answer_faq,
    get_trip_details,
    update_search_state,
)
from agent.tools.base import Tool
from catalog import Catalog

CLEAR_ONLY_FROM_PROMPT = 4  # ADR-0014
UNOFFERED_FROM_PROMPT = 10  # ADR-0020


def build_tools(catalog: Catalog, prompt_version: str = "v3") -> dict[str, Tool]:
    """Build the tools once for `catalog`, by name, in the order sent to the model.

    `prompt_version` gates behaviour that only the newer prompt knows about:
    from v4, `update_search_state` rejects null in `set` (ADR-0014); from v10,
    its destination enum also lists the places with no trips (ADR-0020).
    """
    version = int(prompt_version.removeprefix("v"))
    clear_only = version >= CLEAR_ONLY_FROM_PROMPT
    tools = (
        update_search_state.build(
            catalog, clear_only, unoffered=version >= UNOFFERED_FROM_PROMPT
        ),
        get_trip_details.build(catalog),
        answer_faq.build(catalog),
    )
    return {t.name: t for t in tools}


def run_tool(
    tools: dict[str, Tool], ctx: TurnContext, name: str, args: dict[str, Any]
) -> ToolOutcome:
    """Run the named tool; an unknown name is an error outcome, not an exception."""
    tool = tools.get(name)
    if tool is None:
        valid = ", ".join(sorted(tools))
        return ToolOutcome(f"Unknown tool: {name}. Valid: {valid}", is_error=True)
    return tool.run(ctx, args)


__all__ = ["Tool", "build_tools", "run_tool"]
