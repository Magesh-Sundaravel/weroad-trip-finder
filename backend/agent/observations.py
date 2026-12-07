"""Langfuse observations of a turn: field mapping and failure-proof calls.

The turn collects its LLM calls and tool calls in memory; the pure `*_fields`
functions map them to Langfuse observation fields. Tracing never fails a turn:
every Langfuse call goes through `start` or `finish`, which log and carry on.
"""

import logging
import re
from typing import Any

from agent.trace import LLMCallTrace, ToolCallTrace, TraceRecord

logger = logging.getLogger(__name__)

_DATE_SUFFIX = re.compile(r"-\d{8}$")


def generation_fields(call: LLMCallTrace) -> dict[str, Any]:
    """Map one LLM call to the fields of its Langfuse generation.

    The model is sent without its date suffix: Langfuse's built-in prices match
    the undated id only, so a dated one would cost $0. The answered id goes to
    metadata. The usage keys are the price keys of `observability.prices`.
    """
    return {
        "model": _DATE_SUFFIX.sub("", call.model),
        "usage_details": {
            "input": call.input_tokens,
            "output": call.output_tokens,
            "cache_read_input_tokens": call.cache_read_tokens,
            "cache_creation_input_tokens": call.cache_write_tokens,
        },
        "metadata": {"answered_model": call.model, "stop_reason": call.stop_reason},
    }


def tool_fields(call: ToolCallTrace) -> dict[str, Any]:
    """Map one tool call to the fields of its Langfuse tool observation.

    A rejected call is an ERROR-level observation whose status is the error
    text sent back to the model.
    """
    fields: dict[str, Any] = {
        "input": call.arguments,
        "output": {"is_error": call.is_error, "error": call.error},
    }
    if call.is_error:
        fields |= {"level": "ERROR", "status_message": call.error}
    return fields


def turn_fields(record: TraceRecord, reply: str) -> dict[str, Any]:
    """Map a turn to the fields of its Langfuse span (the trace in `/chat`).

    Args:
        record: The turn's in-memory record.
        reply: The message the turn returned.
    """
    return {
        "input": {
            "message": record.user_message,
            "state_before": record.state_before.model_dump(mode="json"),
        },
        "output": {
            "message": reply,
            "state_after": record.state_after.model_dump(mode="json"),
        },
        "metadata": {
            "turn_id": record.turn_id,
            "prompt_version": record.prompt_version,
            "requested_model": record.requested_model,
            "answered_model": record.answered_model,
            "effort": record.effort,
            "result_trip_ids": record.result_trip_ids,
            "alternative_labels": record.alternative_labels,
            "degraded": record.degraded,
            "degraded_reason": record.degraded_reason,
        },
    }


def start(parent: Any, **fields: Any) -> Any:
    """Start a child observation of `parent` (a Langfuse client or observation).

    Returns:
        The observation, or None when `parent` is None or Langfuse failed.
    """
    if parent is None:
        return None
    try:
        return parent.start_observation(**fields)
    except Exception:  # tracing must never fail the turn
        logger.warning("Langfuse failed to start %s", fields.get("name"), exc_info=True)
        return None


def finish(observation: Any, **fields: Any) -> None:
    """Update the observation with `fields` and end it; a no-op for None."""
    if observation is None:
        return
    try:
        observation.update(**fields)
        observation.end()
    except Exception:  # tracing must never fail the turn
        logger.warning("Langfuse failed to finish an observation", exc_info=True)
