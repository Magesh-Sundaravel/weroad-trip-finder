# Frontend image. Build from the repo root: docker build -f frontend/Dockerfile .
# Carries only frontend/ and the settings module (backend/config.py).
FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv

ENV UV_PYTHON_DOWNLOADS=never \
    UV_LINK_MODE=copy \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app/backend \
    PATH="/app/backend/.venv/bin:$PATH"

WORKDIR /app

# The uv project lives in backend/; the default groups include `frontend`.
COPY backend/pyproject.toml backend/uv.lock backend/.python-version backend/
RUN uv sync --project backend --frozen --no-dev --no-install-project

COPY backend/config.py backend/
COPY frontend/ frontend/

RUN useradd --system --no-create-home --uid 10001 app
USER app

EXPOSE 8501
CMD ["streamlit", "run", "frontend/app.py", "--server.port=8501", "--server.address=0.0.0.0", "--server.headless=true", "--browser.gatherUsageStats=false"]
