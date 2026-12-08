# 0013. One Cloud Run service with a backend sidecar, min=max=1

## Context
The demo needs one public URL (#48). The frontend (Streamlit) calls the backend (FastAPI) over HTTP, and the backend spends the Anthropic key on every `/chat`, so nobody outside the app may reach it. Streamlit keeps session state in the instance's memory, so a second instance would lose a visitor's chat. The service is deployed by hand from a service definition (`deploy/service.yaml`) with `gcloud run services replace`.

## Decision
- One Cloud Run service with two containers. The frontend is the ingress container (the only one with a port); the backend is a sidecar the frontend reaches at `http://localhost:8000` (`API_URL`). The backend has no port and no URL.
- Exactly one instance (`minScale = maxScale = 1`): session state stays on one instance, there is no cold start for the reviewer, and spend is capped.
- `ANTHROPIC_API_KEY` and `LANGFUSE_SECRET_KEY` come from Secret Manager (`secretKeyRef`). Every other variable is a plain env var in the definition, including `DEMO_TODAY`.
- The backend starts first (container dependency) and is ready when its startup probe on `/health` passes.
- `backend/tests/test_deploy_service.py` checks the definition: min=max=1, only the frontend has a port, secrets are references, no literal key.

## Considered Options
- **Two services, backend unauthenticated**: simple to deploy, but the backend is public, so anyone can call `/chat` and spend the Anthropic key.
- **Two services, backend authenticated**: closes the hole, but the Streamlit server must mint ID tokens for every call, which is code and IAM setup for a demo.
- **One container with a supervisor** (both processes in one image): no network hop to configure, but it needs a process manager in the image, mixes two dependency sets, and one crash or restart takes both down.

## Consequences
- Frontend and backend scale together and only to one instance: no horizontal scaling, and a revision rollout restarts both (visitors lose their chat).
- One instance always running costs a little even when idle.
- A deploy needs the owner's GCP project, an Artifact Registry repository and the two secrets; none are in the repo.
