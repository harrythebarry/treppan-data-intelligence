import asyncio
import json
import time
from uuid import UUID

from fastapi import APIRouter, Header, Query
from fastapi.responses import StreamingResponse

from app.db import all_rows, json_safe, one
from app.errors import ServiceError
from app.identity import current_user
from app.jobs import TERMINAL, get_job, retry_job
from app.platform import results
from app.platform.access import signed_in
from app.platform.routes import declare

router = APIRouter(tags=["M4 jobs and evidence"])


@router.post("/jobs/{job_id}/retry", status_code=202)
def retry_failed_job(job_id: UUID):
    return retry_job(job_id)


@router.get("/jobs/{job_id}")
def job_status(job_id: UUID):
    row = results.cut_job(get_job(job_id))
    return {
        k: row[k]
        for k in (
            "id",
            "kind",
            "status",
            "attempts",
            "result",
            "error",
            "created_at",
            "updated_at",
            "publication_id",
            "hidden",
        )
        if k in row
    }


@router.get("/jobs/{job_id}/events")
def job_events(
    job_id: UUID,
    after: int = Query(0, ge=0),
    last_event_id: str | None = Header(None, alias="Last-Event-ID"),
):
    get_job(job_id)
    if last_event_id:
        try:
            after = max(after, int(last_event_id))
        except ValueError:
            raise ServiceError("invalid_event_id", "Last-Event-ID must be an integer.", 422)

    async def stream():
        cursor, deadline = after, time.monotonic() + 60
        while time.monotonic() < deadline:
            job = await asyncio.to_thread(get_job, job_id)
            rows = await asyncio.to_thread(
                all_rows,
                "SELECT * FROM ops.job_events WHERE job_id=:id AND id>:after ORDER BY id",
                {"id": job_id, "after": cursor},
            )
            # The steps of an answer are part of it: they go when the answer is closed.
            closed = job["status"] in TERMINAL and not await asyncio.to_thread(
                results.row_visible, job)
            for row in rows:
                cursor = row["id"]
                if closed:
                    if row["stage"] == "answer_chunk":
                        continue
                    row = dict(row, detail={})
                if (
                    row["stage"] == "answer_chunk"
                    and row["detail"].get("attempt") != job["attempts"]
                ):
                    continue
                event_name = "answer" if row["stage"] == "answer_chunk" else "progress"
                yield f"id: {cursor}\nevent: {event_name}\ndata: {json.dumps(json_safe(dict(row)))}\n\n"
            if job["status"] in TERMINAL:
                yield f"event: done\ndata: {json.dumps({'job_id': str(job_id), 'status': job['status']})}\n\n"
                return
            yield ": heartbeat\n\n"
            await asyncio.sleep(0.35)
        yield 'event: reconnect\ndata: {"message":"Reconnect with Last-Event-ID or poll job status."}\n\n'

    return StreamingResponse(
        stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.get("/queries/{query_id}")
def query_evidence(query_id: UUID):
    row = one("SELECT * FROM ops.queries WHERE id=:id AND user_id=:u", {"id": query_id, "u": current_user()})
    if not row:
        raise ServiceError("not_found", "Query not found.", 404)
    return results.drop_scope(results.require_visible(row))


# What each route needs (app/platform/access.py). A route missing here fails at import.
declare(router, {
    ("POST", "/jobs/{job_id}/retry"): signed_in(),
    ("GET", "/jobs/{job_id}"): signed_in(),
    ("GET", "/jobs/{job_id}/events"): signed_in(),
    ("GET", "/queries/{query_id}"): signed_in(),
})
