"""Langfuse observations of a turn: field mapping and failure-proof calls.

The turn collects its LLM calls and tool calls in memory; the pure `*_fields`
functions map them to Langfuse observation fields. Tracing never fails a turn:
every Langfuse call goes through `start` or `finish`, which log and carry on.
"""

import logging
import re
from typing import TYPE_CHECKING, Any

from agent.trace import LLMCallTrace, ToolCallTrace
from config import Settings

if TYPE_CHECKING:  # agent.turn imports this module
    from agent.turn import ChatRequest, TurnResult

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


def turn_fields(
    settings: Settings, request: "ChatRequest", result: "TurnResult"
) -> dict[str, Any]:
    """Map a turn to the fields of its Langfuse span (the trace in `/chat`).

    Args:
        settings: The settings the turn ran with (model, effort, prompt).
        request: The turn's request: message and state before.
        result: What the turn returned, with its in-memory LLM calls.
    """
    response = result.response
    return {
        "input": {
            "message": request.message,
            "state_before": request.state.model_dump(mode="json"),
        },
        "output": {
            "message": response.message,
            "state_after": response.state.model_dump(mode="json"),
        },
        "metadata": {
            "turn_id": response.turn_id,
            "prompt_version": settings.prompt_version,
            "requested_model": settings.llm_model,
            "answered_model": result.llm_calls[-1].model if result.llm_calls else None,
            "effort": settings.llm_effort,
            "result_trip_ids": [t.id for t in response.results],
            "alternative_labels": [a.label for a in response.alternatives],
            "degraded": response.degraded,
            "degraded_reason": result.degraded_reason,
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
