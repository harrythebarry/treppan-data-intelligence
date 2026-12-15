# syntax=docker/dockerfile:1
# One image for the API, the worker and the one-off jobs (migration, scheduled load, oracle).
#
# Runs as a non-root user with a read-only root file system. Everything the process writes goes to a named volume
# or an emptyDir mounted at one of: /tmp (chart cache), /var/cache/tdi (PDF browser profile), /var/lib/tdi/input
# (landed load folders) and /var/lib/tdi/exports. See deploy/compose.yaml and deploy/k8s/base.

FROM python:3.12-slim-bookworm AS build
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy
WORKDIR /app
COPY --from=ghcr.io/astral-sh/uv:0.9.5 /uv /usr/local/bin/uv
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

FROM python:3.12-slim-bookworm AS final
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    PATH="/app/.venv/bin:$PATH" \
    PLAYWRIGHT_BROWSERS_PATH=/ms-playwright \
    MPLCONFIGDIR=/tmp/matplotlib \
    XDG_CACHE_HOME=/var/cache/tdi \
    HOME=/var/cache/tdi \
    INPUT_DIR=/var/lib/tdi/input \
    EXPORT_DIR=/var/lib/tdi/exports
WORKDIR /app
COPY --from=build /app/.venv /app/.venv
# The PDF browser and its system libraries. apt lists are removed; no compiler is installed in this stage.
RUN /app/.venv/bin/playwright install --with-deps chromium \
    && rm -rf /var/lib/apt/lists/* /root/.cache \
    && chmod -R a+rX /ms-playwright \
    && useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin tdi \
    && mkdir -p /var/cache/tdi /var/lib/tdi/input /var/lib/tdi/exports /tmp/matplotlib \
    && chown -R 10001:10001 /var/cache/tdi /var/lib/tdi
COPY alembic.ini ./
COPY app ./app
COPY migrations ./migrations
COPY context ./context
COPY scripts ./scripts
USER 10001:10001
EXPOSE 8020
HEALTHCHECK --interval=15s --timeout=5s --start-period=40s --retries=5 \
  CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8020/api/v1/health/live', timeout=4)"]
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8020"]
