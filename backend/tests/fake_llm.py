"""A scripted stand-in for the Anthropic client, for tests (no network).

Script a turn as a sequence of model replies, then read back what was sent:

    client = ScriptedClient(
        reply(tool_use("update_search_state", {"set": {"max_price": 1500}})),
        reply(text("Here are trips under €1,500.")),
    )
    ...await run_turn(..., client=client, ...)
    client.requests[0]["messages"]  # the kwargs of each `messages.create` call

A script item that is an exception is raised instead of returned.
"""

import copy
from itertools import count
from typing import Any

from anthropic.types import Message, StopReason, TextBlock, ToolUseBlock, Usage

_ids = count(1)


def text(value: str) -> TextBlock:
    """A text content block."""
    return TextBlock(type="text", text=value)


def tool_use(name: str, input: dict[str, Any], id: str | None = None) -> ToolUseBlock:
    """A tool call content block; the id is generated when not given."""
    return ToolUseBlock(
        type="tool_use", id=id or f"toolu_{next(_ids)}", name=name, input=input
    )


def reply(
    *blocks: TextBlock | ToolUseBlock,
    stop_reason: StopReason | None = None,
    model: str = "claude-haiku-5-5",
    usage: Usage | None = None,
) -> Message:
    """A model response; `stop_reason` defaults from the blocks."""
    if stop_reason is None:
        is_tool = any(b.type == "tool_use" for b in blocks)
        stop_reason = "tool_use" if is_tool else "end_turn"
    return Message(
        id=f"msg_{next(_ids)}",
        type="message",
        role="assistant",
        model=model,
        content=list(blocks),
        stop_reason=stop_reason,
        stop_sequence=None,
        usage=usage or Usage(input_tokens=100, output_tokens=20),
    )


class ScriptedClient:
    """Replays scripted replies and records every request it receives.

    Attributes:
        requests: Deep copies of the kwargs of each `messages.create` call.
    """

    def __init__(self, *script: Message | Exception) -> None:
        self._script = list(script)
        self.requests: list[dict[str, Any]] = []
        self.messages = self

    async def create(self, **kwargs: Any) -> Message:
        """Record the request and return (or raise) the next scripted item."""
        self.requests.append(copy.deepcopy(kwargs))
        if not self._script:
            raise AssertionError("ScriptedClient: script exhausted")
        item = self._script.pop(0)
        if isinstance(item, Exception):
            raise item
        return item
