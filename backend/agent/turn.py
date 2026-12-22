"""One chat turn: the tool-calling loop and the response built by code (ADR-0008)."""

import asyncio
import logging
import time
import uuid
from dataclasses import dataclass
from datetime import date
from typing import Any, Literal, cast

import anthropic
from anthropic.types import Message
from langfuse import Langfuse
from pydantic import BaseModel, ConfigDict, Field

from agent.client import LLMClient
from agent.context import TurnContext
from agent.observations import (
    finish,
    generation_fields,
    start,
    tool_fields,
    turn_fields,
)
from agent.prompt import render_system_prompt
from agent.tools import Tool, build_tools, run_tool
from agent.trace import LLMCallTrace, ToolCallTrace
from catalog import Catalog
from config import Settings
from search import SearchState, TextMatcher, match_in_memory, search
from search.response import SearchResponse, build_response

logger = logging.getLogger(__name__)

# A turn is one user message plus the assistant's reply: 2 history entries.
HISTORY_TURNS = 10
MAX_LLM_CALLS = 5
MAX_TOKENS = 4096
# The turn's root span; the eval runner reads its latency back from Langfuse.
CHAT_TURN_SPAN = "chat-turn"
# One generation per model call; the Anthropic SDK instrumentation adds a twin
# (`anthropic.messages.create`) that the eval runner must not count again.
LLM_CALL_SPAN = "llm-call"
_EPHEMERAL = {"type": "ephemeral"}
DEGRADED_MESSAGE = "Here's what matches your current search; could you rephrase?"

DegradedReason = Literal[
    "loop_cap", "api_error", "refusal", "max_tokens", "model_context_window_exceeded"
]
_DEGRADED_STOP_REASONS = frozenset(
    {"refusal", "max_tokens", "model_context_window_exceeded"}
)


class HistoryEntry(BaseModel):
    """One visible chat message."""

    model_config = ConfigDict(extra="forbid")

    role: Literal["user", "assistant"]
    text: str


class ChatRequest(BaseModel):
    """Body of `POST /chat`.

    Attributes:
        state: The current SearchState (the Page state on the first message).
        history: Visible chat messages before this one, oldest first.
        message: The new user message.
        session_id: Id the frontend makes once per browser session, for the
            per-session turn cap; without it only that cap is skipped.
    """

    model_config = ConfigDict(extra="forbid")

    state: SearchState
    history: list[HistoryEntry] = []
    message: str
    session_id: str | None = Field(default=None, max_length=64)


class ChatResponse(SearchResponse):
    """A `/chat` reply: code-built search results plus the model's message.

    Attributes:
        message: The model's reply text; its only free-form output.
        degraded: True when the turn failed and fell back to a fixed message.
        turn_id: Id of this turn.
    """

    message: str
    degraded: bool
    turn_id: str


@dataclass(frozen=True)
class TurnResult:
    """What one turn returns.

    Attributes:
        response: The chat response.
        llm_calls: Every LLM call that returned, in order.
        tool_calls: Every tool call, in order.
        degraded_reason: Why the turn fell back to the degraded response, or None.
    """

    response: ChatResponse
    llm_calls: list[LLMCallTrace]
    tool_calls: list[ToolCallTrace]
    degraded_reason: DegradedReason | None = None


@dataclass(frozen=True)
class Agent:
    """Everything a turn needs that is fixed for the process.

    Attributes:
        catalog: The catalog to validate and search against.
        settings: Model, effort and prompt version.
        system_prompt: The rendered, byte-stable system prompt.
        tools: The tool definitions sent with every request.
        handlers: The tools by name, to validate and run the model's calls.
        text_matcher: Finds the trips matching a state's text (ADR-0025).
    """

    catalog: Catalog
    settings: Settings
    system_prompt: str
    tools: list[dict[str, Any]]
    handlers: dict[str, Tool]
    text_matcher: TextMatcher = match_in_memory


def build_agent(
    catalog: Catalog,
    settings: Settings,
    text_matcher: TextMatcher = match_in_memory,
) -> Agent:
    """Render the prompt and tool definitions once, for the process."""
    handlers = build_tools(catalog)
    return Agent(
        catalog=catalog,
        settings=settings,
        system_prompt=render_system_prompt(catalog, settings.prompt_version),
        tools=[t.param for t in handlers.values()],
        handlers=handlers,
        text_matcher=text_matcher,
    )


def _history(entries: list[HistoryEntry]) -> list[dict[str, Any]]:
    """Text of the last HISTORY_TURNS turns, starting with a user message."""
    recent = entries[-2 * HISTORY_TURNS :]
    while recent and recent[0].role == "assistant":
        recent = recent[1:]
    return [{"role": e.role, "content": e.text} for e in recent]


def _user_message(message: str, state: SearchState, today: date) -> dict[str, Any]:
    content = (
        f"Demo today: {today.isoformat()}\n"
        f"Current search state: {state.model_dump_json()}\n\n"
        f"User message: {message}"
    )
    return {"role": "user", "content": content}


def _ms_since(start: float) -> float:
    return (time.perf_counter() - start) * 1000


def _text(msg: Message) -> str:
    return "".join(b.text for b in msg.content if b.type == "text")


async def run_turn(
    agent: Agent,
    request: ChatRequest,
    *,
    client: LLMClient,
    today: date,
    langfuse: Langfuse | None = None,
) -> TurnResult:
    """Run one chat turn without HTTP; the seam for the API and evals.

    The model proposes Patches through tools; the loop ends when it replies
    without tool calls. Code then searches the final state and builds every
    field of the response except `message` (rule 5).

    Any failure (the MAX_LLM_CALLS cap, an API error after the SDK's
    retries, or a refusal or truncation stop reason) gives the degraded
    response: the last valid state, its search results, DEGRADED_MESSAGE and
    `degraded=True`, with the reason on the turn result.

    Args:
        agent: The process-wide prompt, tools, catalog and settings.
        request: State, history and the new message.
        client: The real Anthropic client or a scripted fake.
        today: Demo today.
        langfuse: The Langfuse client, or None for no tracing. The turn is
            one `chat-turn` span with a generation per LLM call and a tool
            observation per tool call. The span nests under the caller's
            current Langfuse observation, if any (e.g. an eval case);
            otherwise it is the trace root.

    Returns:
        The chat response, the turn's LLM and tool calls, and any degraded
        reason.
    """
    llm_calls: list[LLMCallTrace] = []
    tool_calls: list[ToolCallTrace] = []
    ctx = TurnContext(
        state=request.state,
        catalog=agent.catalog,
        today=today,
        text_matcher=agent.text_matcher,
    )
    messages: list[Any] = [
        *_history(request.history),
        _user_message(request.message, request.state, today),
    ]
    reason: DegradedReason | None = None
    turn_span = start(langfuse, name=CHAT_TURN_SPAN, as_type="span")
    for _ in range(MAX_LLM_CALLS):
        call_started = time.perf_counter()
        generation = start(turn_span, name=LLM_CALL_SPAN, as_type="generation")
        try:
            msg = await client.messages.create(
                model=agent.settings.llm_model,
                max_tokens=MAX_TOKENS,
                system=[
                    {
                        "type": "text",
                        "text": agent.system_prompt,
                        "cache_control": _EPHEMERAL,
                    }
                ],
                tools=agent.tools,
                tool_choice={"type": "auto"},
                output_config={"effort": agent.settings.llm_effort},
                cache_control=_EPHEMERAL,
                messages=messages,
            )
        except anthropic.APIError as exc:
            logger.exception("LLM call failed after retries")
            finish(generation, level="ERROR", status_message=str(exc))
            reason = "api_error"
            break
        llm_calls.append(LLMCallTrace.from_message(msg, _ms_since(call_started)))
        finish(generation, **generation_fields(llm_calls[-1]))
        if msg.stop_reason in _DEGRADED_STOP_REASONS:
            # Checked before tools run: a truncated tool call must not run.
            reason = cast(DegradedReason, msg.stop_reason)
            break
        messages.append(msg.to_param())
        calls = [b for b in msg.content if b.type == "tool_use"]
        if not calls:
            break
        results = []
        for call in calls:
            tool_started = time.perf_counter()
            tool_span = start(turn_span, name=call.name, as_type="tool")
            # In a thread: a search may query Postgres and embed the text.
            outcome = await asyncio.to_thread(
                run_tool, agent.handlers, ctx, call.name, call.input
            )
            tool_calls.append(
                ToolCallTrace(
                    name=call.name,
                    arguments=call.input,
                    is_error=outcome.is_error,
                    error=outcome.content if outcome.is_error else None,
                    duration_ms=_ms_since(tool_started),
                    faq_ids=list(outcome.faq_ids),
                )
            )
            finish(tool_span, **tool_fields(tool_calls[-1]))
            results.append(
                {
                    "type": "tool_result",
                    "tool_use_id": call.id,
                    "content": outcome.content,
                    "is_error": outcome.is_error,
                }
            )
        messages.append({"role": "user", "content": results})
    else:
        reason = "loop_cap"

    if reason is not None:
        logger.warning("degraded turn: %s", reason)
    scores = await asyncio.to_thread(agent.text_matcher, ctx.state)
    final = build_response(
        ctx.state, search(ctx.state, agent.catalog, today, text_scores=scores)
    )
    response = ChatResponse(
        **dict(final),
        message=DEGRADED_MESSAGE if reason else _text(msg),
        degraded=reason is not None,
        turn_id=uuid.uuid4().hex,
    )
    result = TurnResult(
        response=response,
        llm_calls=llm_calls,
        tool_calls=tool_calls,
        degraded_reason=reason,
    )
    finish(turn_span, **turn_fields(agent.settings, request, result))
    return result
