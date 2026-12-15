"""`GET /metrics`: Prometheus text for the platform's health. Counts, states and timestamps
only: no figure, no name, no id of a person.

    tdi_http_requests_total{status="200"}            requests answered, by status code
    tdi_load_last_run_ok                             1 when the latest load attempt succeeded
    tdi_load_last_success_timestamp_seconds          when the latest load was imported
    tdi_controls_failed                              controls not passing on the current load
    tdi_job_queue_oldest_age_seconds                 age of the oldest queued job (0 when none)
"""

from __future__ import annotations

import threading
from collections import Counter

from fastapi import APIRouter
from fastapi.responses import PlainTextResponse
from sqlalchemy import text

from app.platform.access import public
from app.platform.routes import declare

router = APIRouter(tags=["health"])
_requests: Counter = Counter()
_lock = threading.Lock()


def count_request(status: int) -> None:
    with _lock:
        _requests[int(status)] += 1


def _database_gauges() -> dict[str, float]:
    from app.db import engine

    with engine().connect() as conn:
        last = conn.execute(text(
            "SELECT extract(epoch FROM max(loaded_at)) FROM ops.batches")).scalar()
        failed_sync = conn.execute(text(
            """SELECT status='failed' FROM ops.connection_runs WHERE kind='sync'
               ORDER BY started_at DESC LIMIT 1""")).scalar()
        controls = conn.execute(text(
            """SELECT count(*) FROM ops.control_results c
               JOIN ops.publications p ON p.batch_id=c.batch_id
               JOIN ops.active_publication a ON a.publication_id=p.id
               WHERE c.status <> 'pass'""")).scalar()
        oldest = conn.execute(text(
            """SELECT COALESCE(extract(epoch FROM now() - min(created_at)), 0)
               FROM ops.jobs WHERE status IN ('queued','retrying')""")).scalar()
    return {"tdi_load_last_run_ok": 0 if failed_sync or last is None else 1,
            "tdi_load_last_success_timestamp_seconds": float(last or 0),
            "tdi_controls_failed": float(controls or 0),
            "tdi_job_queue_oldest_age_seconds": float(oldest or 0)}


def render() -> str:
    lines = ["# HELP tdi_http_requests_total Requests answered, by status code.",
             "# TYPE tdi_http_requests_total counter"]
    with _lock:
        counts = sorted(_requests.items())
    lines += [f'tdi_http_requests_total{{status="{status}"}} {n}' for status, n in counts]
    try:
        gauges = _database_gauges()
        up = 1
    except Exception:
        gauges, up = {}, 0
    lines += ["# HELP tdi_database_up Whether the state database answered.",
              "# TYPE tdi_database_up gauge", f"tdi_database_up {up}"]
    for name, value in gauges.items():
        lines += [f"# TYPE {name} gauge", f"{name} {value:g}"]
    return "\n".join(lines) + "\n"


@router.get("/metrics", response_class=PlainTextResponse)
def metrics():
    return PlainTextResponse(render(), media_type="text/plain; version=0.0.4")


declare(router, {("GET", "/metrics"): public()})
