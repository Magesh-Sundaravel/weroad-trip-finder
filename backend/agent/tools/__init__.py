"""Tool registry.

To add a tool, write a module with a `build(catalog)` returning a `Tool`
(args model + handler) and list it in `build_registry`.
"""

from dataclasses import dataclass
from typing import Any

from pydantic import ValidationError

from agent.context import ToolOutcome, TurnContext
from agent.tools import (
    answer_faq,
    get_trip_details,
    update_search_state,
)
from agent.tools.base import Tool
from agent.tools.schema import describe_errors
from catalog import Catalog


@dataclass(frozen=True)
class ToolRegistry:
    """The tools of one catalog: their API definitions and a runner.

    Attributes:
        tools: The tools, in the order sent to the model.
    """

    tools: tuple[Tool, ...]

    @property
    def params(self) -> list[dict[str, Any]]:
        """The tool definitions for the API request."""
        return [t.param for t in self.tools]

    def run(self, ctx: TurnContext, name: str, args: dict[str, Any]) -> ToolOutcome:
        """Validate and run the named tool.

        Unknown tools and invalid arguments are error outcomes, not exceptions.
        """
        tool = next((t for t in self.tools if t.name == name), None)
        if tool is None:
            valid = ", ".join(sorted(t.name for t in self.tools))
            return ToolOutcome(f"Unknown tool: {name}. Valid: {valid}", is_error=True)
        try:
            parsed = tool.args_model.model_validate(args)
        except ValidationError as exc:
            message = tool.invalid_prefix + describe_errors(
                exc, tool.param["input_schema"]
            )
            return ToolOutcome(message, is_error=True)
        return tool.handler(ctx, parsed)


def build_registry(catalog: Catalog) -> ToolRegistry:
    """Build the registry once for `catalog`."""
    return ToolRegistry(
        tools=(
            update_search_state.build(catalog),
            get_trip_details.build(catalog),
            answer_faq.build(catalog),
        )
    )


__all__ = ["Tool", "ToolRegistry", "build_registry"]
