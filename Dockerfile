# syntax=docker/dockerfile:1.7
FROM python:3.12-slim AS base
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy
COPY --from=ghcr.io/astral-sh/uv:0.5.11 /uv /usr/local/bin/uv
WORKDIR /app

# Dependencies first (cached layer)
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --frozen --no-dev --no-install-project

# Application
COPY src ./src
COPY config ./config
COPY tools/download_models.py ./tools/download_models.py
RUN uv sync --frozen --no-dev \
 && uv run --no-sync python tools/download_models.py --dir /app/models

RUN useradd --system --uid 10001 kisikontrol && chown -R kisikontrol /app/models
USER kisikontrol
ENV KISIKONTROL__WORKERS__MODEL_DIR=/app/models \
    PATH="/app/.venv/bin:$PATH"
EXPOSE 8080
HEALTHCHECK --interval=15s --timeout=3s --start-period=60s \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8080/health').status==200 else 1)"
# Run from the virtualenv directly: the non-root user has no home for uv's cache.
CMD ["kisikontrol-server", "--config", "config/default.toml"]
