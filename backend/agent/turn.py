"""One chat turn: the tool-calling loop and the response built by code (ADR-0008)."""

import logging
import uuid
from dataclasses import dataclass
from datetime import date
from typing import Any, Literal

import anthropic
from anthropic.types import Message
from pydantic import BaseModel, ConfigDict

from agent.client import LLMClient
from agent.context import TurnContext
from agent.prompt import render_system_prompt
from agent.tools import run_tool, tool_params
from catalog import Catalog
from config import Settings
from search import SearchState, search
from search.response import SearchResponse, build_response

logger = logging.getLogger(__name__)

# A turn is one user message plus the assistant's reply: 2 history entries.
HISTORY_TURNS = 10
MAX_LLM_CALLS = 5
MAX_TOKENS = 4096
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
    """

    model_config = ConfigDict(extra="forbid")

    state: SearchState
    history: list[HistoryEntry] = []
    message: str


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
    """What one turn returns (the trace is added by a later ticket).

    Attributes:
        response: The chat response.
        degraded_reason: Why the turn fell back to the degraded response, or None.
    """

    response: ChatResponse
    degraded_reason: DegradedReason | None = None


@dataclass(frozen=True)
class Agent:
    """Everything a turn needs that is fixed for the process.

    Attributes:
        catalog: The catalog to validate and search against.
        settings: Model, effort and prompt version.
        system_prompt: The rendered, byte-stable system prompt.
        tools: The tool definitions sent with every request.
    """

    catalog: Catalog
    settings: Settings
    system_prompt: str
    tools: list[dict[str, Any]]


def build_agent(catalog: Catalog, settings: Settings) -> Agent:
    """Render the prompt and tool definitions once, for the process."""
    return Agent(
        catalog=catalog,
        settings=settings,
        system_prompt=render_system_prompt(catalog, settings.prompt_version),
        tools=tool_params(catalog),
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


def _text(msg: Message) -> str:
    return "".join(b.text for b in msg.content if b.type == "text")


async def run_turn(
    agent: Agent, request: ChatRequest, *, client: LLMClient, today: date
) -> TurnResult:
    """Run one chat turn without HTTP; the seam for the API and evals.

    The model proposes Patches through tools; the loop ends when it replies
    without tool calls. Code then searches the final state and builds every
    field of the response except `message` (rule 5).

    Args:
        agent: The process-wide prompt, tools, catalog and settings.
        request: State, history and the new message.
        client: The real Anthropic client or a scripted fake.
        today: Demo today.

    Any failure (the MAX_LLM_CALLS cap, an API error after the SDK's
    retries, or a refusal or truncation stop reason) gives the degraded
    response: the last valid state, its search results, DEGRADED_MESSAGE and
    `degraded=True`, with the reason on the turn result.

    Returns:
        The turn result holding the chat response and any degraded reason.
    """
    ctx = TurnContext(state=request.state, catalog=agent.catalog, today=today)
    messages = _history(request.history) + [
        _user_message(request.message, request.state, today)
    ]
    reason: DegradedReason | None = None
    for _ in range(MAX_LLM_CALLS):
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
        except anthropic.APIError:
            logger.exception("LLM call failed after retries")
            reason = "api_error"
            break
        if msg.stop_reason in _DEGRADED_STOP_REASONS:
            # Checked before tools run: a truncated tool call must not run.
            reason = msg.stop_reason
            break
        messages.append(msg.to_param())
        calls = [b for b in msg.content if b.type == "tool_use"]
        if not calls:
            break
        results = []
        for call in calls:
            outcome = run_tool(ctx, call.name, call.input)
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
    found = build_response(ctx.state, search(ctx.state, agent.catalog, today))
    response = ChatResponse(
        **dict(found),
        message=DEGRADED_MESSAGE if reason else _text(msg),
        degraded=reason is not None,
        turn_id=uuid.uuid4().hex,
    )
    return TurnResult(response=response, degraded_reason=reason)
