from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends

from agent import Agent, ChatRequest, ChatResponse, LLMClient, run_turn
from api.deps import check_state, get_agent, get_llm_client, get_today

router = APIRouter()


@router.post("/chat", response_model_by_alias=False)
async def post_chat(
    body: ChatRequest,
    agent: Annotated[Agent, Depends(get_agent)],
    client: Annotated[LLMClient, Depends(get_llm_client)],
    today: Annotated[date, Depends(get_today)],
) -> ChatResponse:
    """Run one assistant turn from the given state, history and message.

    Raises:
        RequestValidationError: The state names a value not in the catalog (422).
    """
    check_state(body.state, agent.catalog)
    result = await run_turn(agent, body, client=client, today=today)
    return result.response
