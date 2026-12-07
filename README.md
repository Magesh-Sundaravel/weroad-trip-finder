# WeRoad Trip Finder

A conversational search assistant for WeRoad's trip search page. It starts from the user's current search (free text, dates, filters), lets them refine it in natural language over several turns, and always gets them to bookable trips, even when the literal query matches nothing.

**Why:** many users don't know what they want yet, and many text searches return zero results even when matching trips exist.

> **Status:** in progress. Search, the agent, the API, Langfuse tracing and the eval runner are built; the frontend is not built yet.

## How it works

The LLM updates state, and code executes search.

- The model turns each user message into a structured `SearchState` diff via tool calls.
- The search module is pure and deterministic, so it can be unit-tested without a model.
- The agent is a plain tool-calling loop on the provider SDK, with no agent framework.

## Product rules

These are enforced in code (filters, validators, tests), never only in the prompt.

1. **Only bookable departures are shown.**
   - Shown: `salesStatus` not in {`SOLD_OUT`, `NOT_AVAILABLE`, `WAITING_LIST`} and `seatsLeft > 0`.
   - Never shown: `SOLD_OUT`, `NOT_AVAILABLE`, `WAITING_LIST`, or departures starting before **Demo today**.
2. **Zero results is never a dead end.** One constraint at a time is relaxed (never chained), in a fixed, documented order, by dropping it and ranking by distance to it. Up to 2 labelled alternatives ("Keep X, change Y") are returned; if none, the user is told and advised which filter to remove. Rule 1 is never relaxed.
3. **Start from the current search state.** The user never repeats what they already entered on the search page.
4. **Refinements accumulate.** "Only trips with a cooking class", then "I only have 19–24 October", applies both.
5. **Never invent trips, prices, dates or availability.** The LLM interprets and explains; tools retrieve and filter.

## Repository layout

| Path | Contents |
| --- | --- |
| `backend/` | Python 3.12, FastAPI, Pydantic (uv project): search, agent, FAQ, API |
| `frontend/` | Streamlit app: search page and assistant panel, talking to the backend over HTTP |
| `evals/` | Multi-turn conversations with expected state/results, the runner; run results live in Langfuse |
| `docs/` | ADRs (`docs/adr/`), design notes, trade-offs |
| `data/` | Read-only source data (`trips.json`, `faqs.json`) |

### Data

- `trips.json`: 50 trips, each with 10 departures (called "tours" in the raw data, "departures" in code).
- `faqs.json`: 50 FAQs, general or per destination.
- Exported 2026-10-16. Prices, dates and seats are synthetic. The export date is treated as today (**Demo today**, overridable with `DEMO_TODAY`), so the dataset doesn't go stale.

## Getting started

Environment variables are listed in `.env.example`.

```bash
# backend (from backend/)
uv sync
uv run uvicorn main:app --reload
uv run pytest

# frontend (from repo root; backend must be running)
uv run --project backend streamlit run frontend/app.py

# evals (from repo root; needs ANTHROPIC_API_KEY and LANGFUSE_* keys)
PYTHONPATH=backend uv run --project backend python -m evals.run [--model M] [--effort E] [--prompt-version V] [--subset <category|case-id>...] [--name N]
```

## Quality gates

```bash
# once per clone, from the repo root
uv run --project backend pre-commit install
# run everything by hand
uv run --project backend pre-commit run --all-files
```

- **pre-commit** (on every commit): ruff (`--fix`), ruff-format, private-key and large-file checks, pytest.
- **CI** (`.github/workflows/ci.yml`, on pull requests and pushes to main): `uv sync --locked`, `ruff check`, `ruff format --check`, `pytest`. No secrets needed.
- **Claude Code hooks** (`.claude/hooks/`) guard the agent's own actions: destructive git, protected files, ruff on edited files, pytest before it finishes.

## Testing

- Every product rule has at least one test.
- Tests never call real LLM or external APIs. Only evals make real model calls.

## Out of scope (for now)

Real booking/payment integrations, authentication, user accounts, polished UI, real-time availability sync.
