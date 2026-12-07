# Python image shared by api + worker (same workspace, different command).
FROM python:3.12-slim AS base
COPY --from=ghcr.io/astral-sh/uv:0.11 /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never PYTHONUNBUFFERED=1
WORKDIR /app

COPY pyproject.toml uv.lock ./
COPY packages ./packages
COPY apps/api ./apps/api
COPY apps/worker ./apps/worker
COPY apps/mcp ./apps/mcp
RUN uv sync --all-packages --frozen --no-dev

ENV PATH="/app/.venv/bin:$PATH" JOBRADAR_CONFIG=/app/config/config.yaml
RUN useradd -m jobradar && mkdir -p /app/data && chown jobradar /app/data
USER jobradar

FROM base AS api
EXPOSE 8000
CMD ["sh", "-c", "jobradar migrate && uvicorn jobradar_api.main:app --host 0.0.0.0 --port 8000"]

FROM base AS worker
CMD ["jobradar", "schedule"]
