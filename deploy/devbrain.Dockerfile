# syntax=docker/dockerfile:1
# devbrain stands in for Brain in local runs and CI. It is never built for, or deployed to, a cluster.
# Build context: the repository root. brain-side is its own Python project.
FROM python:3.12-slim-bookworm
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 DEVBRAIN_KEY_DIR=/var/lib/devbrain
WORKDIR /srv
COPY brain-side/ ./brain-side/
RUN pip install --no-cache-dir ./brain-side \
    && useradd --uid 10002 --no-create-home --shell /usr/sbin/nologin devbrain \
    && mkdir -p /var/lib/devbrain && chown 10002:10002 /var/lib/devbrain
USER 10002:10002
EXPOSE 8021
HEALTHCHECK --interval=10s --timeout=4s --retries=10 \
  CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8021/health', timeout=3)"]
CMD ["uvicorn", "devbrain.main:app", "--host", "0.0.0.0", "--port", "8021"]
