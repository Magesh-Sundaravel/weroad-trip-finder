from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from langfuse import Langfuse

from agent import Agent, ChatRequest, ChatResponse, LLMClient, run_turn
from api.deps import (
    check_state,
    get_agent,
    get_guard,
    get_langfuse,
    get_llm_client,
    get_today,
)
from guard import AssistantUnavailable, CostGuard
from observability.prices import turn_cost_usd

router = APIRouter()


@router.post(
    "/chat",
    response_model=ChatResponse,
    response_model_by_alias=False,
    responses={
        429: {"model": AssistantUnavailable},
        503: {"model": AssistantUnavailable},
    },
)
async def post_chat(
    body: ChatRequest,
    agent: Annotated[Agent, Depends(get_agent)],
    client: Annotated[LLMClient, Depends(get_llm_client)],
    today: Annotated[date, Depends(get_today)],
    langfuse: Annotated[Langfuse | None, Depends(get_langfuse)],
    guard: Annotated[CostGuard, Depends(get_guard)],
) -> ChatResponse | JSONResponse:
    """Run one assistant turn, and trace it to Langfuse.

    A guard that blocks the turn (kill switch, session or daily limit) answers
    503 or 429 with an `AssistantUnavailable` body before any LLM call.

    Raises:
        RequestValidationError: The state names a value not in the catalog (422).
    """
    blocked = guard.check(body.session_id)
    if blocked:
        return JSONResponse(blocked.body.model_dump(), status_code=blocked.status)
    check_state(body.state, agent.catalog)
    result = await run_turn(agent, body, client=client, today=today, langfuse=langfuse)
    guard.record(body.session_id, turn_cost_usd(result.llm_calls))
    return result.response
