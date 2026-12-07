"""The trace record of one turn, and its cost in USD."""

import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Literal

from anthropic.types import Message, Usage
from pydantic import BaseModel

from search import SearchState

# One id per process: every turn of one server, test or eval run shares it.
RUN_ID = uuid.uuid4().hex


class Price(BaseModel):
    """Prices of one model in USD per million tokens.

    Attributes:
        input: Uncached input tokens.
        output: Output tokens, thinking included.
        cache_write: 5-minute cache write tokens.
        cache_read: Cache read tokens.
    """

    input: float
    output: float
    cache_write: float
    cache_read: float


# Checked against the pricing page on 2026-12-07 (ADR-0006).
PRICES: dict[str, Price] = {
    "claude-haiku-5-5": Price(
        input=0.10, output=0.50, cache_write=0.125, cache_read=0.01
    ),
    "claude-sonnet-5-5": Price(input=2, output=10, cache_write=2.50, cache_read=0.10),
}


def price_for(model: str) -> Price:
    """Return the price of a model.

    Raises:
        ValueError: The model is not in the price table.
    """
    try:
        return PRICES[model]
    except KeyError:
        raise ValueError(
            f"Unknown LLM_MODEL {model!r}: no price for it, so cost can't be "
            f"measured. Priced models: {', '.join(sorted(PRICES))}."
        ) from None


def cost_usd(usage: Usage, price: Price) -> float:
    """Cost in USD of one LLM call."""
    return (
        usage.input_tokens * price.input
        + usage.output_tokens * price.output
        + (usage.cache_creation_input_tokens or 0) * price.cache_write
        + (usage.cache_read_input_tokens or 0) * price.cache_read
    ) / 1_000_000


class ToolCallTrace(BaseModel):
    """One tool call the model made.

    Attributes:
        name: Tool name.
        arguments: Arguments as the model sent them.
        is_error: True when the tool rejected the call.
        error: The error text sent back to the model, if any.
        duration_ms: Time spent running the tool.
    """

    name: str
    arguments: dict[str, Any]
    is_error: bool
    error: str | None
    duration_ms: float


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


class TraceTotals(BaseModel):
    """Totals over every LLM call of a turn.

    Attributes:
        input_tokens: Uncached input tokens.
        output_tokens: Output tokens, thinking included.
        cache_read_tokens: Input tokens read from the cache.
        cache_write_tokens: Input tokens written to the cache.
        cost_usd: Cost of the turn in USD.
        latency_ms: Wall time of the whole turn.
    """

    input_tokens: int
    output_tokens: int
    cache_read_tokens: int
    cache_write_tokens: int
    cost_usd: float
    latency_ms: float


class TraceRecord(BaseModel):
    """One line of the trace: what a turn did and what it cost.

    Attributes:
        turn_id: Id of the turn; equals the response's `turn_id`.
        run_id: Id of the process that ran the turn (`RUN_ID`).
        source: What produced the turn: tests, the dev server or evals.
        timestamp: When the turn started (UTC).
        prompt_version: System prompt version.
        requested_model: The configured model.
        answered_model: The model that produced the last response, if any.
        effort: Effort sent to the model.
        user_message: The new user message.
        state_before: The state the turn started from.
        state_after: The state the response returns.
        tool_calls: Every tool call, in order.
        llm_calls: Every LLM call, in order.
        result_trip_ids: Ids of the trips in the response's results.
        alternative_labels: Labels of the response's alternatives.
        degraded: True when the turn fell back to the degraded response.
        degraded_reason: Why the turn was degraded.
        totals: Tokens, cost and latency of the turn.
    """

    turn_id: str
    run_id: str
    source: Literal["test", "dev", "eval"]
    timestamp: datetime
    prompt_version: str
    requested_model: str
    answered_model: str | None
    effort: str
    user_message: str
    state_before: SearchState
    state_after: SearchState
    tool_calls: list[ToolCallTrace]
    llm_calls: list[LLMCallTrace]
    result_trip_ids: list[int]
    alternative_labels: list[str]
    degraded: bool = False
    degraded_reason: str | None = None
    totals: TraceTotals


def write_trace(record: TraceRecord, trace_dir: Path) -> None:
    """Append the record as one JSON line to the daily file `<UTC date>.jsonl`."""
    trace_dir.mkdir(parents=True, exist_ok=True)
    path = trace_dir / f"{record.timestamp.date().isoformat()}.jsonl"
    with path.open("a", encoding="utf-8") as f:
        f.write(record.model_dump_json() + "\n")
