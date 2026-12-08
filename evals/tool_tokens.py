"""One-off: count the tokens of each tool's result on a fixed set of calls.

From the repo root, with `ANTHROPIC_API_KEY` set (counting calls are free but
need a key):
`PYTHONPATH=backend uv run --project backend python -m evals.tool_tokens`.
Not a test and not part of CI; the numbers go in the PR description.
"""

import json
import logging

import anthropic
from agent.context import TurnContext
from agent.tools import build_tools, run_tool
from catalog import load_catalog
from config import Settings
from search import SearchState

logger = logging.getLogger(__name__)

# (label, tool, arguments, starting state). Dates assume Demo today 2026-10-16.
CALLS: list[tuple[str, str, dict, SearchState]] = [
    ("broad search (empty Patch)", "update_search_state", {}, SearchState()),
    (
        "narrow search (Japan, max 3000 EUR)",
        "update_search_state",
        {"set": {"destinations": ["Japan"], "max_price": 3000}},
        SearchState(),
    ),
    (
        "zero results with Alternatives",
        "update_search_state",
        {"set": {"destinations": ["Japan"], "max_price": 300}},
        SearchState(),
    ),
    ("trip details (trip 2)", "get_trip_details", {"trip_id": 2}, SearchState()),
    (
        "FAQ hit",
        "answer_faq",
        {"question": "What payment methods can I use?"},
        SearchState(),
    ),
    (
        "FAQ miss",
        "answer_faq",
        {"question": "Do you sell xylophones?"},
        SearchState(),
    ),
]


def main() -> None:
    """Print the token count of each fixed tool result."""
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    settings = Settings()
    key = settings.anthropic_api_key
    if key is None:
        raise SystemExit("ANTHROPIC_API_KEY is not set")
    client = anthropic.Anthropic(api_key=key.get_secret_value())
    catalog = load_catalog(settings.data_dir)
    tools = build_tools(catalog, settings.prompt_version)

    def count(text: str) -> int:
        return client.messages.count_tokens(
            model=settings.llm_model, messages=[{"role": "user", "content": text}]
        ).input_tokens

    overhead = count("x") - 1  # fixed per-request framing, not the result
    for label, name, args, state in CALLS:
        ctx = TurnContext(state=state, catalog=catalog, today=settings.demo_today)
        outcome = run_tool(tools, ctx, name, args)
        tokens = count(outcome.content) - overhead
        logger.info("%-40s %6d tokens  (%d chars)", label, tokens, len(outcome.content))
    schema_text = json.dumps([t.param for t in tools.values()])
    logger.info("%-40s %6d tokens", "tool definitions (JSON)", count(schema_text))


if __name__ == "__main__":
    main()
