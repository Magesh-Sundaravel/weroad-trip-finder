from collections.abc import Callable
from dataclasses import dataclass
from functools import cached_property
from typing import Any

from pydantic import BaseModel, ValidationError

from agent.context import ToolOutcome, TurnContext
from agent.tools.schema import describe_errors, wire_schema


@dataclass(frozen=True)
class Tool:
    """One tool the model can call.

    Attributes:
        name: Tool name the model calls.
        args_model: Pydantic model of the arguments, built from the catalog
            (sorted enums, so prompt caching works). Its docstring is the
            tool description and it validates the call.
        handler: Runs a validated call. It reads and may replace `ctx.state`,
            and never raises for bad input: it returns an error outcome.
        strict: Send `strict: true` (the API then enforces the schema).
        invalid_prefix: Put before the message for invalid arguments.
    """

    name: str
    args_model: type[BaseModel]
    handler: Callable[[TurnContext, Any], ToolOutcome]
    strict: bool
    invalid_prefix: str = ""

    @cached_property
    def param(self) -> dict[str, Any]:
        """The tool definition sent in the API request, built once."""
        description, schema = wire_schema(self.args_model)
        return {
            "name": self.name,
            "description": description,
            "strict": self.strict,
            "input_schema": schema,
        }

    def run(self, ctx: TurnContext, args: dict[str, Any]) -> ToolOutcome:
        """Validate `args` and run the handler.

        Invalid arguments are an error outcome, not an exception.
        """
        try:
            parsed = self.args_model.model_validate(args)
        except ValidationError as exc:
            message = self.invalid_prefix + describe_errors(
                exc, self.param["input_schema"]
            )
            return ToolOutcome(message, is_error=True)
        return self.handler(ctx, parsed)
