"""`answer_faq`: find the FAQs that answer a practical question (spec #18, FAQ module).

Read-only: it never changes the state, so the turn's results are unaffected.
"""

from typing import Any

from pydantic import BaseModel

from agent import vocab
from agent.context import ToolOutcome, TurnContext
from agent.tools.base import Tool
from catalog import Catalog
from faq import FaqAnswer, lookup

# Also matched by the eval FAQ scorer.
ANSWER_FAQ = "answer_faq"
NO_COVERAGE = (
    "No coverage: no WeRoad FAQ answers this. Tell the user the FAQs don't "
    "cover it; don't answer from general knowledge."
)


def input_schema(catalog: Catalog) -> dict[str, Any]:
    """Return the schema: a question and an optional catalog destination."""
    return {
        "type": "object",
        "properties": {
            "question": {
                "type": "string",
                "description": "The user's question, in English.",
            },
            "destination": {
                "type": "string",
                "enum": vocab.destinations(catalog),
                "description": "The destination the question is about, if any.",
            },
        },
        "required": ["question"],
        "additionalProperties": False,
    }


class FaqsFound(BaseModel):
    """Tool result when FAQs match."""

    faqs: list[FaqAnswer]


def run(ctx: TurnContext, args: dict[str, Any]) -> ToolOutcome:
    """Look up the FAQs; an unknown destination is an error outcome."""
    destination = args.get("destination")
    valid = vocab.destinations(ctx.catalog)
    if destination is not None and destination.casefold() not in {
        d.casefold() for d in valid
    }:
        return ToolOutcome(
            f"Unknown destination: {destination}. Valid: {', '.join(valid)}",
            is_error=True,
        )
    faqs = lookup(ctx.catalog.faqs, str(args.get("question", "")), destination)
    if not faqs:
        return ToolOutcome(NO_COVERAGE)
    return ToolOutcome(
        FaqsFound(faqs=faqs).model_dump_json(), faq_ids=tuple(f.id for f in faqs)
    )


TOOL = Tool(
    name=ANSWER_FAQ,
    description=(
        "Find WeRoad's FAQs for a practical question (visas, payments, "
        "cancellations, currency, rooms...). Give the destination when the "
        "question is about one. Returns up to 3 FAQs (title, body, url), or "
        "'no coverage'. Doesn't change the search."
    ),
    strict=True,
    input_schema=input_schema,
    run=run,
)
