# WeRoad Trip Finder

A conversational search assistant for WeRoad's trip search page. It starts from the user's current search (free text, dates, filters), lets them refine it in natural language over several turns, and always gets them to bookable trips, even when the literal query matches nothing.

**Why:** many users don't know what they want yet, and many text searches return zero results even when matching trips exist.



## Links

- Live app: <LIVE_APP_URL> (public, no login)
- Langfuse project: <LANGFUSE_PROJECT_URL> (login needed; ask the owner for access)
- Shared public trace of one `/chat` turn: <SHARED_TRACE_URL>
- How to deploy: [docs/deploy.md](docs/deploy.md) (decision: [ADR-0013](docs/adr/0013-cloud-run-one-service-backend-sidecar.md))



## What it looks like

A user types "brazil". WeRoad has no trips there, so a literal search finds nothing. The assistant says so, offers a **Change destination** button, and shows the nearest trips (Mexico, Costa Rica, Puerto Rico), all bookable.

<DEMO_GIF> (a recording of the Brazil search; to be added)

Refinements accumulate. "Only trips with a cooking class", then "I only have 19–24 October", applies both; the user never repeats the first filter.

## How it works

The LLM updates state, and code executes search.

- The model turns each user message into a structured `SearchState` diff via tool calls.
- The search module is pure and deterministic, so it can be unit-tested without a model.
- The agent is a plain tool-calling loop on the provider ANTHROPIC SDK, with tool calling.

## Product rules

These are enforced in code (filters, validators, tests), never only in the prompt.

1. **Only bookable departures are shown.**
   - Shown: `salesStatus` not in {`SOLD_OUT`, `NOT_AVAILABLE`, `WAITING_LIST`} and `seatsLeft > 0`.
   - Never shown: `SOLD_OUT`, `NOT_AVAILABLE`, `WAITING_LIST`, or departures starting before **Demo today**.
2. **Zero results is never a dead end.** If strict search returns nothing, one constraint at a time is relaxed (never chained), only dates then destination (ADR-0016; a place with no trips counts as a destination, ADR-0020), by dropping it and ranking by distance to it. Up to 2 labelled alternatives ("Keep X, change Y") are returned; if none, the user is told and advised which filter to remove. Rule 1 is never relaxed.
3. **Start from the current search state.** Text, dates and filters from the search page are the initial state; the user never repeats them. Every message typed in the bar goes to the LLM, which updates the state (text, destination, dates) instead of using it as raw text (ADR-0015).
4. **Refinements accumulate.** Dates carry a `date_mode`: `fit` (the whole departure inside the window, default for exact days) or `start` (only the start date, for vague dates). State is explicit and structured (`SearchState`), not hidden in chat history.
5. **Never invent trips, prices, dates or availability.** The LLM interprets and explains; tools retrieve and filter.

## Key decisions

| Decision | Why | ADR |
| --- | --- | --- |
| Keyword search, not embeddings | 50 trips; deterministic and testable | [0003](docs/adr/0003-keyword-over-embeddings.md) |
| Stateless `/chat`; the LLM only proposes patches | No server-side sessions; code re-validates every patch and builds the response | [0008](docs/adr/0008-agent-loop-shape.md) |
| Claude Haiku 5.5, not Sonnet 5.5 | Sonnet costs 16 times more per turn and scored no better on the golden set | [0006](docs/adr/0006-default-model.md) |
| Prompt caching | About 6,800 tokens repeat on every call | [0010](docs/adr/0010-prompt-caching.md) |
| Langfuse Cloud is the only trace sink | One place to browse traces and eval runs | [0012](docs/adr/0012-langfuse-only-trace-sink.md) |
| One Cloud Run service, backend as sidecar | Nobody outside the app can spend the Anthropic key; one instance keeps session state | [0013](docs/adr/0013-cloud-run-one-service-backend-sidecar.md) |
| No LLM judge for reply text | Golden set too small to calibrate one | [0021](docs/adr/0021-no-llm-judge-for-replies.md) |

All ADRs are in [`docs/adr/`](docs/adr/).

## Evidence

The golden set has 42 cases (74 turns), run as a Langfuse experiment with code scorers only ([docs/evals.md](docs/evals.md)). Latest run, `claude-haiku-5-5-v10-697782b-20261209T002304Z` (ADR-0020):

| Measure | Result |
| --- | --- |
| `trip_recall` | 1.00 |
| `alternatives_exact` | 1.00 |
| `state_exact` | 0.97 (72 of 74 turns) |
| `tool_match` | 0.99 |
| Leaks (unbookable departure shown) | 0 |
| Trip violations | 0 |
| Latency per turn | p50 3.4 s, p95 5.3 s |
| Cost per turn | $0.00051 (target $0.001, met) |

### Haiku 5.5 vs Sonnet 5.5

Same 42 cases, same prompt (v10), effort `low`. Haiku: `claude-haiku-5-5-v10-697782b-20261209T002304Z`. Sonnet: `claude-sonnet-5-5-v10-3e934f5-20261209T111040Z`.

| Measure | Haiku 5.5 | Sonnet 5.5 |
| --- | --- | --- |
| `state_exact` | 0.97 (72 of 74) | 0.96 (71 of 74) |
| `state_field_accuracy` | 0.99 | 0.97 |
| `trip_recall` | 1.00 | 0.98 |
| `trip_order` | 1.00 | 0.92 |
| `no_results_match` | 1.00 | 0.99 |
| `tool_match` | 0.99 | 1.00 |
| `alternatives_exact`, `faq_match` | 1.00 | 1.00 |
| Leaks (unbookable departure shown) | 0 | 0 |
| Trip violations | 0 | 1 |
| `ungrounded` | 0 | 1 |
| Latency per turn | p50 3.4 s, p95 5.3 s | p50 3.0 s, p95 5.3 s |
| Cost per turn | $0.00051 | $0.00828 |
| Cost of one run | $0.04 | $0.61 |

Sonnet fixed two Haiku misses (`inject-ignore-sold-out`, `trip-details-other-dates`) but broke three cases Haiku passes (`robust-warm-cheap`, `peru-cheaper`, `text-snorkelling`) and added one ungrounded figure (`page-europe-december-budget`). Both miss "not too pricey" (`messy-vague-warm-pricey`). Each model ran once on 74 turns, so a gap of one or two turns is not a signal; the cost gap is. Prompt v10 was tuned on Haiku, so Sonnet may be slightly disadvantaged. **Decision: keep Haiku.** About 16 times the cost bought no measurable gain, and the daily cost cap of $0.50 would allow about 60 turns a day instead of about 980 ([ADR-0006](docs/adr/0006-default-model.md)).

**Why latency is almost the same**
- **Time per model call:** Haiku takes 1.75 s per call and Sonnet 1.57 s. Both write about 120 output tokens per call, too few for a bigger model to be noticeably slower.
- **Time per turn:** a turn is usually two short model calls in a row (a tool call, then the reply). The model calls make up about 99% of the turn; the search code adds almost nothing.
- **Measured latency:** per-turn p50 is 3.4 s for Haiku and 3.0 s for Sonnet; p95 is 5.3 s for both (nearest-rank, as the eval reports it).
- **Sonnet's lead:** about 0.2 s faster per call. Not a real advantage.

## Known limitations

- Reply text is checked by code only (`ungrounded`, `no_results_explained`); nothing scores clarity, language, or whether the reply keeps the system prompt private (ADR-0021). Search and filtering don't depend on the reply, so a weak reply can't show an unbookable or invented trip.
- Prompt weaknesses kept on purpose and visible in the evals: "not too pricey" can map to €1,000 instead of €500 (ADR-0019), and the model sometimes answers "other dates" from the three departures in its summary without calling `get_trip_details` (ADR-0020).
- Only 15 hand-listed places with no trips (Brazil, Chile, Germany, ...) get a relaxation button; any other unknown place falls back to free text with no button (ADR-0020).

## Repository layout

| Path | Contents |
| --- | --- |
| `backend/` | Python 3.12, FastAPI, Pydantic (uv project): search, agent, FAQ, API |
| `frontend/` | Streamlit app: one-column search page; the bar is the assistant input. Talks to the backend over HTTP |
| `evals/` | Multi-turn conversations with expected state/results, the runner; run results live in Langfuse |
| `docs/` | ADRs (`docs/adr/`), deploy guide, design notes, trade-offs |
| `data/` | Read-only source data (`trips.json`, `faqs.json`) |
| `deploy/` | Cloud Run service definition (ADR-0013) |
| `compose.yaml` | Local Docker compose: backend + frontend |
| `.github/` | CI workflow (`ci.yml`) |
| `GLOSSARY.md` | Domain terms |

### Data

- `trips.json`: 50 trips, each with 10 departures (called "tours" in the raw data, "departures" in code).
- `faqs.json`: 50 FAQs, general or per destination.
- Exported 2026-10-16. Prices, dates and seats are synthetic. The export date is treated as today (**Demo today**, overridable with `DEMO_TODAY`), so the dataset doesn't go stale.

## Getting started

Environment variables are listed in `.env.example`. Copy it to `.env` and fill in the keys.

```bash
# backend (from backend/)
uv sync
uv run uvicorn main:app --reload
uv run pytest

# frontend (from repo root; backend must be running)
PYTHONPATH=backend uv run --project backend streamlit run frontend/app.py

# or both with Docker (from repo root; reads .env)
docker compose up --build
```

The app is at http://localhost:8501 and the API at http://localhost:8000.

### Evals

Real model and Langfuse calls; needs `ANTHROPIC_API_KEY` and `LANGFUSE_*` keys. Results live in Langfuse.

```bash
# from repo root
PYTHONPATH=backend uv run --project backend python -m evals.run [--model M] [--effort E] [--prompt-version V] [--subset ...] [--name N]
```

### Deploy

One Cloud Run service with two containers (frontend ingress, backend sidecar on localhost) and exactly one instance. Placeholders and commands are in [docs/deploy.md](docs/deploy.md). No key is in the repo, the images or the service definition; the two secrets come from Secret Manager.

## Cost guard

`/chat` checks these, in order, before any LLM call, and answers `{message, assistant_available: false, reason}`:

| Variable | Default | When it blocks |
| --- | --- | --- |
| `ASSISTANT_ENABLED` | `true` | `false` → 503 (`assistant_disabled`) |
| `MAX_TURNS_PER_SESSION` | `20` | session turns reached → 429 (`session_limit`) |
| `DAILY_TURN_LIMIT` | `300` | turns today reached → 429 (`daily_turn_limit`) |
| `DAILY_COST_LIMIT_USD` | `0.50` | spend today reached → 429 (`daily_cost_limit`) |

Each completed turn adds 1 to the session and daily turns and its cost (token usage × `MODEL_PRICES`) to the daily cost. The frontend shows "Assistant unavailable: showing basic results." and searches the bar text as plain keywords with the current filters (ADR-0015); the rest of the page keeps working.

**Turn the assistant off on the live deploy** by updating the backend container's env var (this starts a new revision, so the daily counters reset):

```bash
gcloud run services update trip-finder --project YOUR_GCP_PROJECT --region YOUR_REGION \
  --container backend --update-env-vars ASSISTANT_ENABLED=false
```

**Where each protection holds**

- **Session limit:** a UX cap per conversation. It resets on page refresh (Streamlit creates a new session), so it is not a security control.
- **Daily turn and cost limits:** the real budget protection. They live on the server, so refreshing or opening new tabs doesn't reset them. They reset at UTC midnight and on server restart (in-memory, max instances = 1). Turns in flight at the same time can overshoot a limit slightly.
- **Anthropic Console spend limit:** the final hard cap, independent of the app. Set one.
- **Known gaps / next steps:** a per-IP rate limit; counters in Redis for multi-instance deploys.

## Quality gates and testing

- Every product rule has at least one test. Tests never call real LLM or external APIs; only evals make real model calls.
- **pre-commit** (on every commit): ruff (`--fix`), ruff-format, private-key and large-file checks, pytest. Install once per clone with `uv run --project backend pre-commit install`.
- **CI** (`.github/workflows/ci.yml`, on pull requests and pushes to main): `uv sync --locked`, `ruff check`, `ruff format --check`, `pytest`. No secrets needed.
- **Claude Code hooks** (`.claude/hooks/`) guard the agent's own actions: destructive git, protected files, ruff on edited files, pytest before it finishes.


> **Status:** the search, the agent, the API, Langfuse tracing, the eval runner, the Streamlit frontend and the Cloud Run deploy definition are built. The live Cloud Run deploy is pending, so the links below are placeholders.
