from datetime import date

from fastapi import Request
from fastapi.exceptions import RequestValidationError
from langfuse import Langfuse

from agent import Agent, LLMClient
from catalog import Catalog
from config import get_settings
from guard import CostGuard
from search import SearchState, TextMatcher


def get_catalog(request: Request) -> Catalog:
    """Return the catalog the app loaded at startup."""
    return request.app.state.catalog


def get_text_matcher(request: Request) -> TextMatcher:
    """Return how the app matches free text (hybrid, or in memory)."""
    return request.app.state.text_matcher


def get_today() -> date:
    """Return Demo today from settings."""
    return get_settings().demo_today


def get_agent(request: Request) -> Agent:
    """Return the prompt, tools and catalog the app built at startup."""
    return request.app.state.agent


def get_llm_client(request: Request) -> LLMClient:
    """Return the LLM client the app built at startup (tests override this)."""
    return request.app.state.llm_client


def get_guard(request: Request) -> CostGuard:
    """Return the cost guard the app built at startup (tests override this)."""
    return request.app.state.guard


def get_langfuse(request: Request) -> Langfuse | None:
    """Return the Langfuse client built at startup, or None when tracing is off."""
    return request.app.state.langfuse


def check_state(state: SearchState, catalog: Catalog) -> None:
    """Reject a state naming values not in the catalog, as a 422.

    Raises:
        RequestValidationError: A destination, continent, type or mood is unknown.
    """
    try:
        state.check_against(catalog)
    except ValueError as exc:
        raise RequestValidationError(
            [{"type": "value_error", "loc": ("body", "state"), "msg": str(exc)}]
        ) from exc
