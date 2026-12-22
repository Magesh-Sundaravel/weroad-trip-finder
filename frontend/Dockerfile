# Frontend image. Build from the repo root: docker build -f frontend/Dockerfile .
# Carries only frontend/ and the settings module (backend/config.py).
FROM python:3.12-slim-bookworm AS builder

COPY --from=ghcr.io/astral-sh/uv:0.13.13 /uv /usr/local/bin/uv

ENV UV_PYTHON_DOWNLOADS=never \
    UV_LINK_MODE=copy \
    UV_COMPILE_BYTECODE=1

WORKDIR /app

# One uv project for the whole repo; the default groups include `frontend`.
COPY pyproject.toml uv.lock .python-version ./
RUN uv sync --frozen --no-dev --no-install-project


FROM python:3.12-slim-bookworm

ENV PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app/backend \
    PATH="/app/.venv/bin:$PATH" \
    HOME=/tmp

WORKDIR /app

RUN useradd --system --no-create-home --uid 10001 app

COPY --from=builder /app/.venv /app/.venv
COPY backend/config.py backend/
COPY frontend/ frontend/
COPY .streamlit/ .streamlit/

USER app

# Cloud Run sets PORT (to the container's containerPort); 8080 when run locally.
EXPOSE 8080
CMD ["sh", "-c", "exec streamlit run frontend/app.py --server.port=${PORT:-8080} --server.address=0.0.0.0 --server.headless=true --browser.gatherUsageStats=false"]
