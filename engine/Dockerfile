FROM python:3.12-slim-bookworm
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 MPLCONFIGDIR=/tmp/matplotlib
WORKDIR /app
COPY --from=ghcr.io/astral-sh/uv:0.9.5 /uv /usr/local/bin/uv
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project \
    && .venv/bin/playwright install --with-deps chromium \
    && useradd --create-home --uid 10001 syncra
COPY . .
ENV PATH="/app/.venv/bin:$PATH" PLAYWRIGHT_BROWSERS_PATH=/ms-playwright XDG_CACHE_HOME=/tmp/syncra-cache
RUN mkdir -p /ms-playwright /app/storage/exports \
    && cp -a /root/.cache/ms-playwright/. /ms-playwright/ \
    && chmod -R a+rX /ms-playwright \
    && chown -R syncra:syncra /app/storage
USER syncra
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
