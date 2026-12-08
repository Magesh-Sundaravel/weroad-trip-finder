"""`answer_faq`: find the FAQs that answer a practical question (spec #18, FAQ module).

Read-only: it never changes the state, so the turn's results are unaffected.
"""

from typing import Annotated, Any, Literal

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field
from pydantic.json_schema import SkipJsonSchema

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


class FaqsFound(BaseModel):
    """Tool result when FAQs match."""

    faqs: list[FaqAnswer]


def build(catalog: Catalog) -> Tool:
    """Build the tool; `destination` is an enum of the catalog's destinations."""
    destinations = vocab.destinations(catalog)
    canonical = {d.casefold(): d for d in destinations}
    destination_enum = Literal[tuple(destinations)]  # type: ignore[valid-type]

    def _canonical_case(value: Any) -> Any:
        return (
            canonical.get(value.casefold(), value) if isinstance(value, str) else value
        )

    class AnswerFaqArgs(BaseModel):
        """Find WeRoad's FAQs for a practical question. Returns up to 3 FAQs
        (title, body, url), or 'no coverage'.

        Use when: the user asks a practical question (visas, payments,
        cancellations, currency, rooms, flights). Give the destination when the
        question is about one.
        Don't use when: the user wants to change the search (use
        update_search_state) or asks about one trip's itinerary (use
        get_trip_details). If it returns no coverage, say the FAQs don't cover
        it; never answer from general knowledge. It doesn't change the search.
        """

        model_config = ConfigDict(extra="forbid")

        question: str = Field(description="The user's question, in English.")
        destination: Annotated[
            destination_enum | SkipJsonSchema[None], BeforeValidator(_canonical_case)
        ] = Field(
            default=None,
            description="The destination the question is about, if any.",
        )

    def handler(ctx: TurnContext, args: AnswerFaqArgs) -> ToolOutcome:
        """Look up the FAQs for the question."""
        faqs = lookup(ctx.catalog.faqs, args.question, args.destination)
        if not faqs:
            return ToolOutcome(NO_COVERAGE)
        return ToolOutcome(
            FaqsFound(faqs=faqs).model_dump_json(), faq_ids=tuple(f.id for f in faqs)
        )

    return Tool(name=ANSWER_FAQ, args_model=AnswerFaqArgs, handler=handler, strict=True)
