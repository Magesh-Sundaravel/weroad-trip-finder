from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from agent.context import ToolOutcome, TurnContext
from catalog import Catalog


@dataclass(frozen=True)
class Tool:
    """One tool the model can call.

    Attributes:
        name: Tool name the model calls.
        description: What the tool does and when to use it.
        strict: Send `strict: true` (the API then enforces the schema).
        input_schema: Builds the JSON schema from the catalog; must be
            deterministic (sorted enums) so prompt caching works.
        run: Runs a call. It reads and may replace `ctx.state`, and never
            raises for bad input: it returns an error outcome instead.
    """

    name: str
    description: str
    strict: bool
    input_schema: Callable[[Catalog], dict[str, Any]]
    run: Callable[[TurnContext, dict[str, Any]], ToolOutcome]

    def param(self, catalog: Catalog) -> dict[str, Any]:
        """Return the tool definition sent in the API request."""
        return {
            "name": self.name,
            "description": self.description,
            "strict": self.strict,
            "input_schema": self.input_schema(catalog),
        }
