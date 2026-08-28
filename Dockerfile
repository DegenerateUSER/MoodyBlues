# syntax=docker/dockerfile:1.7
FROM node:22.22.2-alpine AS frontend
WORKDIR /src/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
ARG VITE_SUPABASE_URL
ARG VITE_SUPABASE_PUBLISHABLE_KEY
ENV VITE_SUPABASE_URL=$VITE_SUPABASE_URL
ENV VITE_SUPABASE_PUBLISHABLE_KEY=$VITE_SUPABASE_PUBLISHABLE_KEY
RUN test -n "$VITE_SUPABASE_URL" \
 && test -n "$VITE_SUPABASE_PUBLISHABLE_KEY" \
 && npm run build

FROM python:3.12-slim AS python
COPY --from=ghcr.io/astral-sh/uv:0.12.7 /uv /uvx /bin/
WORKDIR /app
RUN apt-get update \
 && apt-get install --yes --no-install-recommends ca-certificates libgomp1 \
 && rm -rf /var/lib/apt/lists/*
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project
ENV EMBEDDING_CACHE_DIR=/app/models
RUN .venv/bin/python -c \
  "from fastembed import TextEmbedding; TextEmbedding(model_name='sentence-transformers/all-MiniLM-L6-v2', cache_dir='/app/models')"

FROM python:3.12-slim AS runtime
RUN apt-get update \
 && apt-get install --yes --no-install-recommends ca-certificates libgomp1 \
 && rm -rf /var/lib/apt/lists/*
RUN groupadd --system app && useradd --system --gid app --home /app app
WORKDIR /app
ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    EMBEDDING_CACHE_DIR=/app/models \
    ENVIRONMENT=production \
    HOST=0.0.0.0 \
    PORT=8000
COPY --from=python --chown=app:app /app/.venv /app/.venv
COPY --from=python --chown=app:app /app/models /app/models
COPY --chown=app:app backend/ backend/
COPY --chown=app:app static/ static/
COPY --from=frontend --chown=app:app /src/frontend/dist frontend/dist
USER app
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=3s --start-period=20s --retries=3 \
  CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/livez', timeout=2)"]
CMD ["uvicorn", "backend.main:app", "--host", "0.0.0.0", "--port", "8000", \
     "--workers", "2", "--limit-concurrency", "200", "--timeout-keep-alive", "5", \
     "--timeout-graceful-shutdown", "30", "--ws-max-size", "66560", "--no-server-header"]
