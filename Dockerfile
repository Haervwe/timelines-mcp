# syntax=docker/dockerfile:1

# ---- Build: resolve the locked dependencies into a virtualenv ----
FROM ghcr.io/astral-sh/uv:python3.12-bookworm-slim AS builder

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never

WORKDIR /app

# Dependencies first, so this layer is reused until uv.lock changes.
RUN --mount=type=cache,target=/root/.cache/uv \
    --mount=type=bind,source=uv.lock,target=uv.lock \
    --mount=type=bind,source=pyproject.toml,target=pyproject.toml \
    uv sync --locked --no-dev --no-install-project

COPY pyproject.toml uv.lock README.md LICENSE ./
COPY src ./src
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-dev --no-editable

# ---- Runtime ----
FROM python:3.12-slim-bookworm

RUN useradd --create-home --uid 1000 app \
    && mkdir /data \
    && chown app:app /data

COPY --from=builder --chown=app:app /app/.venv /app/.venv

# Serve MCP over HTTP by default. HTTP mode needs the FASTMCP_SERVER_AUTH_*
# variables (see docs/JWT_SETUP.md). For a local single-user server use
# `docker run -i -e FASTMCP_TRANSPORT=stdio`.
ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    FASTMCP_TRANSPORT=http \
    FASTMCP_HOST=0.0.0.0 \
    FASTMCP_PORT=8000 \
    SQLITE_PATH=/data/timelines.db \
    CHROMA_PERSIST_DIR=/data/chroma_db

USER app
WORKDIR /data
VOLUME ["/data"]
EXPOSE 8000

ENTRYPOINT ["python", "-m", "timelines_mcp"]
