---
paths:
  - "backend/**"
---

# Backend

## Layout
Flat layout: packages sit directly under `backend/`.
- `main.py` — creates the FastAPI app (lifespan, CORS, routers). No routes.
- `config.py` — pydantic-settings `Settings` class and `get_settings()`. The only place env vars are read; also used by the frontend for `API_URL`.
- `catalog/` — typed read-only catalog: models, loader, continent map, bookable predicate.
- `search/` — deterministic search over trips + departures: structured filters (dates, price, duration, destination, tags), keyword + LLM-synonym text match, bookable filter, relaxation logic for zero results.
  - Dates follow `SearchState.date_mode`: `fit` (default; `startingDate >= date_from` and `endingDate <= date_to`) or `start` (only `startingDate` in the window).
  - Relaxation (ADR-0004): relaxing a constraint means dropping it and ranking by distance to it; one constraint at a time, in the order dates, budget, duration, text, travel types, destination (same continent; for a place with no trips, ADR-0020, the destinations of its region or continent), continent. If none finds anything, return up to 3 closest trips: those missing the fewest constraints, each naming them (ADR-0023). Never relax `travelers`: if it causes zero results, the message names it ("no departure has N seats left; try a smaller group"), next to any alternatives with enough seats. Ranking (strict results and alternatives, unless the relaxation defines its own): the state's `sort`, else match score, then earliest bookable departure. Return the first 2 that produce results as labelled alternatives ("Keep X, change Y"), skipping any whose trip IDs repeat an earlier alternative. Never relax the bookable filter. If nothing is found, say so and suggest which filter to remove.
- `store/` — Postgres (ADR-0025): schema, ingest, catalog loading and the hybrid text index. It only scores text; `search()` stays pure and applies every filter. Without `DATABASE_URL`, or when Postgres is down, the JSON files and `search/text.py` are used.
- `agent/` — plain tool-calling loop on the provider SDK. Turns user messages into `SearchState` updates, calls search tools, writes the reply. Small, typed tool set. Prompts in `agent/prompts/` as versioned files, not inline strings; changing a prompt means re-running evals. No LangGraph/LangChain unless a real need appears (multi-step graphs, checkpointing, multiple agents).
- `faq/` — answers FAQ-style questions from `data/faqs.json`.
- `api/` — HTTP endpoints. Frontend sends current search state + message, gets back updated state, results and reply.
- `observability/` — Langfuse, the only trace sink (ADR-0012): `tracing.py` builds the client (tracing off in tests or without both keys), `prices.py` registers model prices so Langfuse computes cost (run by hand).
- `tests/` — pytest suite.