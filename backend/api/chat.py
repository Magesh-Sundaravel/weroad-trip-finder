import asyncio
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends
from langfuse import Langfuse

from agent import Agent, ChatRequest, ChatResponse, LLMClient, run_turn
from agent.trace import write_trace
from api.deps import check_state, get_agent, get_langfuse, get_llm_client, get_today

router = APIRouter()


@router.post("/chat", response_model_by_alias=False)
async def post_chat(
    body: ChatRequest,
    agent: Annotated[Agent, Depends(get_agent)],
    client: Annotated[LLMClient, Depends(get_llm_client)],
    today: Annotated[date, Depends(get_today)],
    langfuse: Annotated[Langfuse | None, Depends(get_langfuse)],
) -> ChatResponse:
    """Run one assistant turn, trace it to Langfuse and append it to `TRACE_DIR`.

    Raises:
        RequestValidationError: The state names a value not in the catalog (422).
    """
    check_state(body.state, agent.catalog)
    result = await run_turn(agent, body, client=client, today=today, langfuse=langfuse)
    await asyncio.to_thread(write_trace, result.trace, agent.settings.trace_dir)
    return result.response
