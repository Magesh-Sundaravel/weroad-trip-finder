# CLAUDE.md

Conversational search assistant for WeRoad's trip search page. It starts from the user's current search (free text, dates, filters), lets them refine it in natural language over several turns, and always gets them to bookable trips — even when the literal query matches nothing.

Why: many users don't know what they want yet, and many text searches return zero results even when matching trips exist.

## Stack

- Python 3.12 everywhere, one uv project at the repo root (`pyproject.toml`, `uv.lock`, `.python-version`) for backend, frontend and evals
- Backend: FastAPI, Pydantic
- Data: Postgres with pgvector, filled from `data/` by `python -m store.ingest`; without `DATABASE_URL`, the JSON files and a keyword search (ADR-0025)
- Frontend: Streamlit, calls the FastAPI backend over HTTP (`httpx`). Uses the same uv environment.
- Agent: plain tool-calling loop on the provider SDK, no agent framework unless a real need appears (see `.claude/rules/backend.md`)

## Product rules (non-negotiable)

Enforce in code (filters, validators, tests), never only in the prompt.

1. **Only bookable departures are shown.** Bookable means:
   - `salesStatus` is not in {`SOLD_OUT`, `NOT_AVAILABLE`, `WAITING_LIST`} **and** `seatsLeft > 0`.

   Never show those three statuses (even if `seatsLeft > 0`) or departures starting before **Demo today**. Filter in the search layer, before anything reaches the LLM or UI.
2. **Zero results is never a dead end.** If strict search returns nothing, relax one constraint at a time by dropping it and ranking by distance to it, and return up to 2 labelled alternatives ("Keep X, change Y"). If no single change is enough, show up to 3 closest trips, each saying which filters it doesn't match (ADR-0023). Only if the remaining filters exclude everything, say so and suggest which filter to remove. Never relax rule 1.
3. **Start from the current search state.** Text, dates and filters from the search page are the initial state; the user never repeats them. Every message to the assistant goes to the LLM, which updates the state (text, destination, dates) instead of using it as raw text; the search bar is a plain keyword search (ADR-0024).
4. **Refinements accumulate.** "Only trips with a cooking class" then "I only have 19–24 October" → both apply. Dates carry a `date_mode`: `fit` (the whole departure inside the window, default for exact days) or `start` (only the start date, for vague dates). State is explicit and structured (`SearchState`), not hidden in chat history.
5. **Never invent trips, prices, dates or availability.** Everything shown comes from the data. The LLM interprets intent and explains; tools retrieve and filter.

## Architecture

**The LLM updates state, code executes search.** The model outputs a structured `SearchState` diff via tool calls; the search module is pure, deterministic and unit-testable.

- `backend/` — search, agent, FAQ, API. Details in `.claude/rules/backend.md`.
- `frontend/` — Streamlit app: search page with a keyword bar, and the assistant in a sidebar panel (ADR-0024). Talks to the backend only through the API. Details in `.claude/rules/frontend.md`.
- `evals/` — repo root: multi-turn conversations with expected search state / results, the runner (`evals/run.py`). Run results live in Langfuse, not the repo (ADR-0012). Details in `.claude/rules/evals.md` and `docs/evals.md`.
- `deploy/` + `compose.yaml` — Cloud Run service definition (ADR-0013) and local Docker compose (backend + frontend).
- Python conventions: `.claude/rules/python.md`.
- `docs/` — ADRs in `docs/adr/`, design notes, trade-offs.
- `data/` — read-only source data. Never rewrite these files.
  - `trips.json` — `travels[]`: 50 trips (title, destination, continent, days, travel style/types, mood scores, itinerary, rating). Each has `tours[]`: 10 departures (`startingDate`, `endingDate`, `priceEur`, `basePriceEur`, `salesStatus`, `seatsLeft`, `ageBand`, …). In code, a "tour" is a **departure**.
  - `faqs.json` — `faqs[]`: 50 FAQs (`scope` general or per destination, `title`, `body`, `url`).
  - Exported 2026-10-16; prices, dates and seats are synthetic. The export date is treated as today — **Demo today**, overridable with `DEMO_TODAY` (ADR-0001) — so departures keep their raw dates and the dataset doesn't go stale.

## Testing

- Every product rule has at least one test. A failing product-rule test blocks the change.
- Quality gates, one job each: Claude hooks (`.claude/hooks/`) guard Claude's own actions (ruff on every edited `.py`, mypy and pytest at Stop); pre-commit guards manual commits (ruff, secrets, large files, mypy, pytest); CI (`.github/workflows/ci.yml`) is the final gate (ruff, format check, mypy, pytest). Don't run them by hand as a final step.
- Tests never call real LLM or external APIs; mock them. Only evals make real model calls.

## Guardrails

- Env vars are listed in `.env.example` (`.env` is blocked).
- Hooks block some actions (edits to `.env*` except `.env.example`, `uv.lock`, `package-lock.json`, `.git/`; `rm -rf`, pushes to main/master, `git clean -f`, `--no-verify`). If a hook blocks you, tell me what you wanted to do. Don't work around it.

## Workflow

1. `/grill-with-docs` — agree scope before any code.
2. `/to-spec` — publish the spec as a GitHub issue.
3. `/to-tickets` — split the spec into sub-issues with blocking dependencies.
4. `/implement-spec` — build; use `/tdd` for search and agent logic.
5. `eval-runner` agent — run if the agent, prompts or search changed.
6. `/pr` — write the PR body. `/code-review` already runs inside `/implement-spec`; run it by hand only for changes made outside it.

First time in a fresh clone: `/setup-matt-pocock-skills` (issue tracker, labels, doc layout).

- Record notable decisions as ADRs in `docs/adr/` (what, why, alternatives rejected).
- Domain terms live in `GLOSSARY.md`. Add new ones there (via `/grill-with-docs` or `/domain-modeling`); don't invent them in code.
- Unsure about scope? Leave it out and note it in `docs/` rather than half-building it.

## Out of scope (for now)

Real booking/payment integrations, authentication, user accounts, polished UI, real-time availability sync.

## Agent skills

### Issue tracker

Issues and specs live in GitHub Issues for `Magesh-Sundaravel/weroad-trip-finder` (via `gh`). See `docs/agents/issue-tracker.md`.

### Domain docs

Single-context: one `GLOSSARY.md` and `docs/adr/` at the repo root. See `docs/agents/domain.md`.
