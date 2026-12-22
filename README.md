# WeRoad Trip Finder

A conversational search assistant for WeRoad's trip search page. It starts from the user's current search (free text, dates, filters), lets them refine it in natural language over several turns, and always gets them to bookable trips, even when the literal query matches nothing.

**Why:** many users don't know what they want yet, and many text searches return zero results even when matching trips exist.

## What it looks like

A user tells the assistant "I want to go somewhere warm". It picks destinations, shows the trips and asks when they want to travel. They answer "in January", then "under €1000". Each message updates the same search, so earlier choices stay applied and the user never repeats them. The search bar next to it searches the trips directly, without the assistant.

![The search page: the assistant panel on the left has picked warm destinations and asks when to travel; the matching trips are on the right](docs/images/assistant-panel.png)

## Links

- Live app: https://trip-finder-504201805547.europe-west8.run.app (public, no login)
- Important decisions, in plain language: [docs/DECISIONS.md](docs/DECISIONS.md)
- How to deploy: [docs/deploy.md](docs/deploy.md) (decision: [ADR-0013](docs/adr/0013-cloud-run-one-service-backend-sidecar.md))

## How it works

The LLM updates state, and code executes search.

- The model turns each user message into a structured `SearchState` diff via tool calls.
- Postgres finds the trips that match the text, by words and by meaning, and fixes typos.
- The search module applies every filter and ranks the trips. It is pure and deterministic, so it can be unit-tested without a model or a database.
- The agent is a plain tool-calling loop on the Anthropic SDK.

## Product rules

These are enforced in code (filters, validators, tests), never only in the prompt.

1. **Only bookable departures are shown.**
   - Shown: `salesStatus` not in {`SOLD_OUT`, `NOT_AVAILABLE`, `WAITING_LIST`} and `seatsLeft > 0`.
   - Never shown: `SOLD_OUT`, `NOT_AVAILABLE`, `WAITING_LIST`, or departures starting before **Demo today**.
2. **Zero results is never a dead end.** If strict search returns nothing, one constraint at a time is relaxed by dropping it and ranking by distance to it, and up to 2 labelled alternatives ("Keep X, change Y") are shown. If no single change is enough, the page shows up to 3 closest trips, each saying which filters it doesn't match (ADR-0023). Rule 1 is never relaxed.
3. **Start from the current search state.** Text, dates and filters from the search page are the initial state; the user never repeats them. Every message to the assistant goes to the LLM, which updates the state (text, destination, dates) instead of using it as raw text; the search bar searches its text directly, with no LLM (ADR-0024).
4. **Refinements accumulate.** Dates carry a `date_mode`: `fit` (the whole departure inside the window, default for exact days) or `start` (only the start date, for vague dates). State is explicit and structured (`SearchState`), not hidden in chat history.
5. **Never invent trips, prices, dates or availability.** The LLM interprets and explains; tools retrieve and filter.

## Key decisions

| Decision | Why | ADR |
| --- | --- | --- |
| Hybrid search in Postgres (full text, typo correction, embeddings) | Finds trips by meaning and despite typos; filters stay in tested code | [0025](docs/adr/0025-hybrid-search-in-postgres.md) |
| Stateless `/chat`; the LLM only proposes patches | No server-side sessions; code re-validates every patch and builds the response | [0008](docs/adr/0008-agent-loop-shape.md) |
| Claude Haiku 5.5, not Sonnet 5.5 | Sonnet costs 16 times more per turn and scored no better on the golden set | [0006](docs/adr/0006-default-model.md) |
| Prompt caching | About 6,800 tokens repeat on every call | [0010](docs/adr/0010-prompt-caching.md) |
| Langfuse Cloud is the only trace sink | One place to browse traces and eval runs | [0012](docs/adr/0012-langfuse-only-trace-sink.md) |
| One Cloud Run service, backend as sidecar | Nobody outside the app can spend the Anthropic key; one instance keeps session state | [0013](docs/adr/0013-cloud-run-one-service-backend-sidecar.md) |
| No LLM judge for reply text | Golden set too small to calibrate one | [0021](docs/adr/0021-no-llm-judge-for-replies.md) |

The 8 decisions that shaped the project are summarised in [docs/DECISIONS.md](docs/DECISIONS.md). All ADRs are in [`docs/adr/`](docs/adr/).

## Evidence

The golden set has 52 cases (87 turns), run as a Langfuse experiment with code scorers only ([docs/evals.md](docs/evals.md)). Latest run, `claude-haiku-5-5-v14-dfb2ffc-20261222T114527Z` (ADR-0024), made before hybrid search; search quality with it is measured in [ADR-0025](docs/adr/0025-hybrid-search-in-postgres.md):

| Measure | Result |
| --- | --- |
| `trip_recall` | 1.00 |
| `alternatives_exact` | 1.00 |
| `state_exact` | 1.00 (87 of 87 turns) |
| `tool_match` | 1.00 |
| `question_match` (asks when vague, stops when specific) | 1.00 (10 of 10 turns; 24 of 25 when the cases with wording the prompt doesn't quote were replayed five times) |
| Leaks (unbookable departure shown) | 0 |
| Trip violations | 0 |
| Latency per turn | p50 3.8 s, p95 6.1 s |
| Cost per turn | $0.00058 (target $0.001, met) |

### Haiku 5.5 vs Sonnet 5.5

Same 42 cases, same prompt (v10, before ADR-0023): Haiku matched Sonnet on search state and was better on trip recall and order, at about 1/16 of the cost per turn ($0.00051 vs $0.00828). **Decision: keep Haiku.** Full comparison table and latency analysis: [docs/evals.md](docs/evals.md#haiku-55-vs-sonnet-55); decision: [ADR-0006](docs/adr/0006-default-model.md).

## Known limitations

- When no FAQ covers a question, the reply says so but sometimes still links an unrelated FAQ (2 of 5 replays of a weather question, ADR-0024).
- On a phone the assistant panel starts closed, behind the » button (ADR-0024).
- A reply can pair a real price with the wrong departure date; `ungrounded` checks prices and dates separately, so it misses this. Giving the model the dates of the lowest price reduces it, and the trip cards always come from the data (ADR-0023).
- Reply text is checked by code only (`ungrounded`, `no_results_explained`); nothing scores clarity, language, or whether the reply keeps the system prompt private (ADR-0021). Search and filtering don't depend on the reply, so a weak reply can't show an unbookable or invented trip.
- Prompt weaknesses kept on purpose and visible in the evals: "not too pricey" can map to €1,000 instead of €500 (ADR-0019), and the model sometimes answers "other dates" from the three departures in its summary without calling `get_trip_details` (ADR-0020).
- Only 15 hand-listed places with no trips (Brazil, Chile, Germany, ...) get trips from the same region when nothing matches; any other unknown place is searched as free text, so the trips offered instead are unrelated to it (ADR-0020, ADR-0023).

## Repository layout

| Path | Contents |
| --- | --- |
| `pyproject.toml`, `uv.lock` | The one Python project: dependencies for backend, frontend and evals |
| `backend/` | FastAPI, Pydantic: search, Postgres store, agent, FAQ, API |
| `frontend/` | Streamlit app: search page with a search bar, and the assistant in a sidebar panel. Talks to the backend over HTTP |
| `evals/` | Multi-turn conversations with expected state/results, the runner; run results live in Langfuse |
| `docs/` | ADRs (`docs/adr/`), deploy guide, design notes, trade-offs |
| `data/` | Read-only source data (`trips.json`, `faqs.json`) |
| `deploy/` | Cloud Run service definition (ADR-0013) |
| `compose.yaml` | Local Docker compose: Postgres, ingest, backend, frontend |
| `.github/` | CI (`ci.yml`) and automatic deploy (`deploy.yml`) workflows |
| `GLOSSARY.md` | Domain terms |

### Data

- `trips.json`: 50 trips, each with 10 departures (called "tours" in the raw data, "departures" in code).
- `faqs.json`: 50 FAQs, general or per destination.
- Exported 2026-10-16. Prices, dates and seats are synthetic. The export date is treated as today (**Demo today**, overridable with `DEMO_TODAY`), so the dataset doesn't go stale.

## Getting started

You need [uv](https://docs.astral.sh/uv/). It installs Python 3.12 and every dependency. The backend, frontend and evals share one environment, defined by `pyproject.toml` and `uv.lock` at the repo root. **Run every command below from the repo root.**

### 1. Install

```bash
uv sync
cp .env.example .env
```

In `.env`, uncomment `ANTHROPIC_API_KEY` and set it. Only the assistant needs it; the search bar and filters work without it. The other variables are optional and explained in the file.

### 2. Run

Use two terminals:

```bash
# terminal 1: the API, http://localhost:8000
PYTHONPATH=backend uv run uvicorn main:app --reload --reload-dir backend
```

```bash
# terminal 2: the app, http://localhost:8501
PYTHONPATH=backend uv run streamlit run frontend/app.py
```

`PYTHONPATH=backend` lets Python find the backend packages.

### 3. Turn on hybrid search (optional)

Without a database, text search uses a simpler keyword match over the JSON files. For hybrid search, set `DATABASE_URL` in `.env` to a Postgres with pgvector ([Neon setup](docs/deploy.md#database-neon)), then load the trips once and restart the API:

```bash
PYTHONPATH=backend uv run python -m store.ingest
```

This replaces the trips already in that database.

### Or run everything with Docker

This starts Postgres, loads the trips, and runs the API and the app. It needs the `.env` file from step 1, but always uses its own local database.

```bash
docker compose up --build
```

The app is then at http://localhost:8080 and the API at http://localhost:8000.

### Tests

```bash
uv run pytest
```

The Postgres tests are skipped unless `TEST_DATABASE_URL` is set. It must be a throwaway database, because the tests wipe it.

### Evals

Real model and Langfuse calls; needs `ANTHROPIC_API_KEY` and `LANGFUSE_*` keys. Results live in Langfuse.

```bash
PYTHONPATH=backend uv run python -m evals.run [--model M] [--effort E] [--prompt-version V] [--subset ...] [--name N]
```

Search quality alone (no model calls; needs an ingested `DATABASE_URL`):

```bash
PYTHONPATH=backend uv run python -m evals.search_quality
```

### Deploy

One Cloud Run service with two containers (frontend ingress, backend sidecar on localhost) and exactly one instance. Placeholders and commands are in [docs/deploy.md](docs/deploy.md). No key is in the repo, the images or the service definition; the three secrets come from Secret Manager. Postgres is hosted on Neon.

## Cost guard

`/chat` checks these, in order, before any LLM call, and answers `{message, assistant_available: false, reason}`:

| Variable | Default | When it blocks |
| --- | --- | --- |
| `ASSISTANT_ENABLED` | `true` | `false` → 503 (`assistant_disabled`) |
| `MAX_TURNS_PER_SESSION` | `20` | session turns reached → 429 (`session_limit`) |
| `DAILY_TURN_LIMIT` | `300` | turns today reached → 429 (`daily_turn_limit`) |
| `DAILY_COST_LIMIT_USD` | `0.50` | spend today reached → 429 (`daily_cost_limit`) |

Each completed turn adds 1 to the session and daily turns and its cost (token usage × `MODEL_PRICES`) to the daily cost. The frontend shows "Assistant unavailable: showing basic results." and searches the bar text directly with the current filters (ADR-0024); the rest of the page keeps working.

Turning the assistant off on the live deploy, and where each protection holds: [docs/deploy.md](docs/deploy.md#cost-guard-operations).

## Quality gates and testing

Every product rule has at least one test, and tests never call a real LLM. Quality gates run at three levels: Claude Code hooks, pre-commit (install once with `uv run pre-commit install`) and CI (`.github/workflows/ci.yml`: ruff, format check, pytest).
