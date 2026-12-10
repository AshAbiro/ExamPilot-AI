# syntax=docker/dockerfile:1.7
#
# ExamPilot AI backend image (FastAPI + Alembic migrations).
# Build from the repository root:
#   docker build -f infrastructure/docker/backend.Dockerfile -t exampilot-backend .
#
# The source keeps the repository layout (/app/backend, /app/ai_engine,
# /app/data_pipeline) so Alembic finds backend/alembic.ini and migrations.

ARG PYTHON_IMAGE=python:3.12-slim-bookworm

FROM ghcr.io/astral-sh/uv:0.13.13 AS uv

FROM ${PYTHON_IMAGE} AS builder
COPY --from=uv /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    UV_PROJECT_ENVIRONMENT=/opt/venv
WORKDIR /app
# Dependencies first (cached unless the lock file changes). Only runtime
# dependencies are installed: no dev tools, no optional AI/ML extras.
COPY pyproject.toml uv.lock README.md ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-install-project

FROM ${PYTHON_IMAGE} AS runtime
RUN groupadd --system --gid 10001 exampilot \
 && useradd --system --uid 10001 --gid exampilot --home-dir /app --no-create-home \
        --shell /usr/sbin/nologin exampilot
ENV PATH=/opt/venv/bin:$PATH \
    PYTHONPATH=/app/backend:/app \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    EXAMPILOT_ENVIRONMENT=production \
    EXAMPILOT_LOG_JSON=true
WORKDIR /app
COPY --from=builder /opt/venv /opt/venv
COPY backend/alembic.ini backend/alembic.ini
COPY backend/migrations backend/migrations
COPY backend/app backend/app
COPY ai_engine ai_engine
COPY data_pipeline data_pipeline
# Tests are excluded by .dockerignore. Fail the build early if imports break.
RUN python -c "import app.main, ai_engine.gateway, data_pipeline.source_registry.loader"

USER exampilot
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD ["python", "-c", "import sys, urllib.request; r = urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=3); sys.exit(0 if r.status == 200 else 1)"]

# Behind a reverse proxy, set --forwarded-allow-ips to the proxy address.
CMD ["uvicorn", "app.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000", "--no-server-header"]
