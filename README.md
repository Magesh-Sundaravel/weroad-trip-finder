# WeRoad Trip Finder

A conversational search assistant for WeRoad's trip search page. It starts from the user's current search (free text, dates, filters), lets them refine it in natural language over several turns, and always gets them to bookable trips, even when the literal query matches nothing.

**Why:** many users don't know what they want yet, and many text searches return zero results even when matching trips exist.

> **Status:** the search, the agent, the API, Langfuse tracing, the eval runner, the Streamlit frontend and the Cloud Run deploy definition are built. The live Cloud Run deploy is pending, so the links below are placeholders.

## Links

- Live app: <LIVE_APP_URL> (public, no login)
- Langfuse project: <LANGFUSE_PROJECT_URL> (login needed; ask the owner for access)
- Shared public trace of one `/chat` turn: <SHARED_TRACE_URL>
- Decision record for the deploy: [ADR-0013](docs/adr/0013-cloud-run-one-service-backend-sidecar.md)

The Langfuse Hobby plan shows only the last 30 days of history, so older traces and runs may not be visible. ADRs quote their numbers inline for that reason (ADR-0012).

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
2. **Zero results is never a dead end.** If strict search returns nothing, one constraint at a time is relaxed (never chained), only dates then destination (ADR-0016; a place with no trips counts as a destination, ADR-0020), by dropping it and ranking by distance to it. Up to 2 labelled alternatives ("Keep X, change Y") are returned; if none, the user is told and advised which filter to remove. Rule 1 is never relaxed.
3. **Start from the current search state.** Text, dates and filters from the search page are the initial state; the user never repeats them. Every message typed in the bar goes to the LLM, which updates the state (text, destination, dates) instead of using it as raw text (ADR-0015).
4. **Refinements accumulate.** "Only trips with a cooking class", then "I only have 19–24 October", applies both. Dates carry a `date_mode`: `fit` (the whole departure inside the window, default for exact days) or `start` (only the start date, for vague dates). State is explicit and structured (`SearchState`), not hidden in chat history.
5. **Never invent trips, prices, dates or availability.** The LLM interprets and explains; tools retrieve and filter.

## Repository layout

| Path | Contents |
| --- | --- |
| `backend/` | Python 3.12, FastAPI, Pydantic (uv project): search, agent, FAQ, API |
| `frontend/` | Streamlit app: one-column search page; the bar is the assistant input. Talks to the backend over HTTP |
| `evals/` | Multi-turn conversations with expected state/results, the runner; run results live in Langfuse |
| `docs/` | ADRs (`docs/adr/`), design notes, trade-offs |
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

One Cloud Run service with two containers (frontend ingress, backend sidecar on localhost) and exactly one instance (ADR-0013). The definition is `deploy/service.yaml`. Run these by hand from the repo root; they need your own GCP project.

**Replace these placeholders before deploying:**

| Placeholder | Where | What |
| --- | --- | --- |
| `YOUR_GCP_PROJECT` | `deploy/service.yaml`, commands below | GCP project id |
| `YOUR_REGION` | `deploy/service.yaml`, commands below | Cloud Run and Artifact Registry region |
| `YOUR_REPO` | `deploy/service.yaml`, commands below | Artifact Registry repository name |
| `YOUR_TAG` | `deploy/service.yaml`, commands below | Image tag |
| `YOUR_SERVICE_ACCOUNT` | `deploy/service.yaml` | Runtime service account (needs Secret Manager Secret Accessor on both secrets) |
| `YOUR_ANTHROPIC_SECRET_NAME` | `deploy/service.yaml` | Secret Manager secret holding the Anthropic key |
| `YOUR_LANGFUSE_SECRET_NAME` | `deploy/service.yaml` | Secret Manager secret holding the Langfuse secret key |
| `YOUR_LANGFUSE_PUBLIC_KEY` | `deploy/service.yaml` | Langfuse public key (`pk-lf-...`) |
| `trip-finder` | `deploy/service.yaml` `metadata.name`, commands below | Service name (change if you like) |
| `<LIVE_APP_URL>` | this README | URL printed by the deploy |
| `<LANGFUSE_PROJECT_URL>` | this README | Your Langfuse project |
| `<SHARED_TRACE_URL>` | this README | A trace shared publicly from Langfuse |

```bash
IMAGES=YOUR_REGION-docker.pkg.dev/YOUR_GCP_PROJECT/YOUR_REPO

# once: secrets (paste the value on stdin; never commit it)
gcloud secrets create YOUR_ANTHROPIC_SECRET_NAME --project YOUR_GCP_PROJECT --data-file=-
gcloud secrets create YOUR_LANGFUSE_SECRET_NAME --project YOUR_GCP_PROJECT --data-file=-

# build and push both images
docker build -f backend/Dockerfile -t $IMAGES/trip-finder-backend:YOUR_TAG .
docker build -f frontend/Dockerfile -t $IMAGES/trip-finder-frontend:YOUR_TAG .
docker push $IMAGES/trip-finder-backend:YOUR_TAG
docker push $IMAGES/trip-finder-frontend:YOUR_TAG

# deploy
gcloud run services replace deploy/service.yaml --project YOUR_GCP_PROJECT --region YOUR_REGION

# once: allow public access to the frontend (the backend has no URL)
gcloud run services add-iam-policy-binding trip-finder --project YOUR_GCP_PROJECT --region YOUR_REGION \
  --member=allUsers --role=roles/run.invoker
```

No key is in the repo, the images or the service definition; the two secrets come from Secret Manager.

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
