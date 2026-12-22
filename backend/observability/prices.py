"""Langfuse model price definitions for the models the assistant calls.

With these prices Langfuse computes the cost of every generation, so cost never
shows $0. Idempotent: a model Langfuse already manages is left alone, and a
project definition that already exists is not duplicated. Run by hand:

    uv run python -m observability.prices
"""

import logging
import re
from typing import Any, Literal

from langfuse import Langfuse
from langfuse.api import ModelUsageUnit, PricingTierInput
from pydantic import BaseModel

from agent.trace import LLMCallTrace
from config import get_settings
from observability.tracing import langfuse_keys_set

logger = logging.getLogger(__name__)


# USD per MTok, checked against the pricing page on 2026-12-07 (ADR-0006).
# Cache write is the 5-minute price (ADR-0010). Keys are Langfuse usage types and
# match its built-in Anthropic definitions; generations must send the same keys.
class ModelPrice(BaseModel):
    """USD per MTok for one model, by Langfuse usage type.

    Attributes:
        input: Uncached input tokens.
        output: Output tokens.
        cache_creation_input_tokens: Cache write (5-minute).
        cache_read_input_tokens: Cache read.
    """

    input: float
    output: float
    cache_creation_input_tokens: float
    cache_read_input_tokens: float


MODEL_PRICES: dict[str, ModelPrice] = {
    "claude-haiku-5-5": ModelPrice(
        input=0.10,
        output=0.50,
        cache_creation_input_tokens=0.125,
        cache_read_input_tokens=0.01,
    ),
    "claude-sonnet-5-5": ModelPrice(
        input=2.0,
        output=10.0,
        cache_creation_input_tokens=2.50,
        cache_read_input_tokens=0.10,
    ),
}


def turn_cost_usd(calls: list[LLMCallTrace]) -> float:
    """Price a turn's LLM calls from their token usage, in USD.

    A model missing from `MODEL_PRICES` is priced like the most expensive known
    one, so the cost guard never under-counts.
    """
    dearest = max(MODEL_PRICES.values(), key=lambda p: p.output)
    total = 0.0
    for call in calls:
        price = next(
            (p for name, p in MODEL_PRICES.items() if call.model.startswith(name)),
            dearest,
        )
        total += (
            call.input_tokens * price.input
            + call.output_tokens * price.output
            + call.cache_write_tokens * price.cache_creation_input_tokens
            + call.cache_read_tokens * price.cache_read_input_tokens
        ) / 1e6
    return total


Action = Literal["managed", "exists", "created"]


def _list_definitions(models: Any) -> list[Any]:
    definitions: list[Any] = []
    page = 1
    while True:
        result = models.list(page=page, limit=100)
        definitions.extend(result.data)
        if page >= result.meta.total_pages:
            return definitions
        page += 1


def ensure_model_prices(models: Any) -> dict[str, Action]:
    """Create a project price definition for each model in `MODEL_PRICES` if needed.

    Args:
        models: The Langfuse `api.models` resource (`list` and `create`).

    Returns:
        What happened per model: `managed` (a Langfuse or organization
        definition already prices it), `exists` (a project definition with that
        name exists) or `created`.
    """
    definitions = _list_definitions(models)
    actions: dict[str, Action] = {}
    for name, per_mtok in MODEL_PRICES.items():
        if any(
            d.scope != "PROJECT" and re.match(d.match_pattern, name)
            for d in definitions
        ):
            actions[name] = "managed"
        elif any(d.model_name == name for d in definitions):
            actions[name] = "exists"
        else:
            models.create(
                model_name=name,
                match_pattern=rf"(?i)^{re.escape(name)}(-\d{{8}})?$",
                unit=ModelUsageUnit.TOKENS,
                pricing_tiers=[
                    PricingTierInput(
                        name="Standard",
                        is_default=True,
                        priority=0,
                        conditions=[],
                        prices={k: v / 1e6 for k, v in per_mtok.model_dump().items()},
                    )
                ],
            )
            actions[name] = "created"
    return actions


def main() -> None:
    """Ensure the model prices in the Langfuse project from Settings."""
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    settings = get_settings()
    secret = settings.langfuse_secret_key
    if secret is None or not langfuse_keys_set(settings):
        raise SystemExit("Set LANGFUSE_PUBLIC_KEY and LANGFUSE_SECRET_KEY first.")
    client = Langfuse(
        public_key=settings.langfuse_public_key,
        secret_key=secret.get_secret_value(),
        base_url=settings.langfuse_base_url,
        tracing_enabled=False,
    )
    for name, action in ensure_model_prices(client.api.models).items():
        logger.info("%s: %s", name, action)


if __name__ == "__main__":
    main()
