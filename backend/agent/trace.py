"""The in-memory record of a turn's LLM calls and tool calls.

Nothing is written locally: the turn maps these to Langfuse observations
(`agent.observations`), and Langfuse computes cost (ADR-0012).
"""

from typing import Any

from anthropic.types import Message
from pydantic import BaseModel


class ToolCallTrace(BaseModel):
    """One tool call the model made.

    Attributes:
        name: Tool name.
        arguments: Arguments as the model sent them.
        is_error: True when the tool rejected the call.
        error: The error text sent back to the model, if any.
        duration_ms: Time spent running the tool.
        faq_ids: IDs of the FAQs `answer_faq` returned, best first.
    """

    name: str
    arguments: dict[str, Any]
    is_error: bool
    error: str | None
    duration_ms: float
    faq_ids: list[int] = []


class LLMCallTrace(BaseModel):
    """One LLM call of the loop.

    Attributes:
        model: The model that answered (from the response).
        latency_ms: Wall time of the call.
        input_tokens: Uncached input tokens.
        output_tokens: Output tokens, thinking included.
        cache_read_tokens: Input tokens read from the cache.
        cache_write_tokens: Input tokens written to the cache.
        stop_reason: Why the model stopped.
    """

    model: str
    latency_ms: float
    input_tokens: int
    output_tokens: int
    cache_read_tokens: int
    cache_write_tokens: int
    stop_reason: str | None

    @classmethod
    def from_message(cls, msg: Message, latency_ms: float) -> "LLMCallTrace":
        """Read the model, usage and stop reason of a response."""
        u = msg.usage
        return cls(
            model=msg.model,
            latency_ms=latency_ms,
            input_tokens=u.input_tokens,
            output_tokens=u.output_tokens,
            cache_read_tokens=u.cache_read_input_tokens or 0,
            cache_write_tokens=u.cache_creation_input_tokens or 0,
            stop_reason=msg.stop_reason,
        )
