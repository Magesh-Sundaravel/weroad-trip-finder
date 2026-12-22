# Backend image. Build from the repo root: docker build -f backend/Dockerfile .
# Stage 1 installs the locked, production-only dependencies; stage 2 copies the
# finished venv, so uv and the build cache never reach the final image.
FROM python:3.12-slim-bookworm AS builder

COPY --from=ghcr.io/astral-sh/uv:0.13.13 /uv /usr/local/bin/uv

ENV UV_PYTHON_DOWNLOADS=never \
    UV_LINK_MODE=copy \
    UV_COMPILE_BYTECODE=1

WORKDIR /app/backend

# Dependencies first (cached layer); no dev group, no frontend group.
COPY backend/pyproject.toml backend/uv.lock backend/.python-version ./
RUN uv sync --frozen --no-dev --no-group frontend --no-install-project


# The embedding model is baked in, so a start needs no download.
COPY backend/store/embedder.py /tmp/embedder.py
RUN PYTHONPATH=/tmp .venv/bin/python -c "from embedder import Embedder; Embedder('/app/models')"


FROM python:3.12-slim-bookworm

ENV PYTHONUNBUFFERED=1 \
    PATH="/app/backend/.venv/bin:$PATH" \
    EMBEDDING_CACHE_DIR=/app/models \
    HF_HUB_OFFLINE=1

WORKDIR /app/backend

RUN useradd --system --no-create-home --uid 10001 app

COPY --from=builder /app/backend/.venv /app/backend/.venv
COPY --from=builder --chown=app /app/models /app/models
COPY backend/ ./
COPY data/ /app/data/

USER app

# Runs as a Cloud Run sidecar: no ingress, so it keeps a fixed port that the
# frontend reaches on localhost. It does not read $PORT (deploy/service.yaml).
EXPOSE 8000
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]
