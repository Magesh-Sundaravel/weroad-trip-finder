---
paths:
  - "backend/**"
---

# Backend

## Layout
Flat layout: packages sit directly under `backend/`.
- `main.py` — creates the FastAPI app (lifespan, CORS, routers). No routes.
- `config.py` — pydantic-settings `Settings` class and `get_settings()`. The only place env vars are read; also used by the frontend for `API_URL`.
- `search/` — deterministic search over trips + departures: structured filters (dates, price, duration, destination, tags), text/semantic match, bookable filter, relaxation logic for zero results.
- `agent/` — plain tool-calling loop on the provider SDK. Turns user messages into `SearchState` updates, calls search tools, writes the reply. Small, typed tool set. Prompts in `agent/prompts/` as versioned files, not inline strings; changing a prompt means re-running evals. No LangGraph/LangChain unless a real need appears (multi-step graphs, checkpointing, multiple agents).
- `faq/` — answers FAQ-style questions from `data/faqs.json`.
- `api/` — HTTP endpoints. Frontend sends current search state + message, gets back updated state, results and reply.
- `tests/` — pytest suite.