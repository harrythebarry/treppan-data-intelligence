"""Tasks tracked to a figure (web/src/features/data/http/evidence.ts, `/tracked-tasks`). The task page itself, with its
evidence and comments, is the Evidence module's (`/tasks/...`).

    GET  /tracked-tasks?kpi=&slice=&open=    mine, and those on figures I see; every read cut to my access
    GET  /tracked-tasks/suggest?kpi=&slice=&signal=    what a new task starts from
    POST /tracked-tasks                      raise it in Brain, as me
    GET  /tracked-tasks/{tracked_id}
    POST /tracked-tasks/{tracked_id}:watch
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request

from app.platform.access import needs, signed_in
from app.platform.actor import Actor
from app.platform.errors import DataError
from app.platform.http import idempotency_key, write

from . import service
from .schemas import RaiseTask

router = APIRouter(prefix="/tracked-tasks", tags=["tasks"])
SIGNED_IN = needs(signed_in())


@router.get("")
def tracked_tasks(kpi: str | None = None, slice: str | None = None, open: bool = False, actor: Actor = Depends(SIGNED_IN)):
    return {"items": service.tracked_tasks(actor, kpi, slice, open), "next": None}


@router.get("/suggest")
def suggest(kpi: str, slice: str = "Group", signal: str | None = None, actor: Actor = Depends(SIGNED_IN)):
    return service.suggest(actor, kpi, slice, signal)


@router.post("", status_code=201)
def raise_task(body: RaiseTask, request: Request, actor: Actor = Depends(SIGNED_IN)):
    if actor.previewing:
        raise DataError("forbidden", "Nothing can be changed while previewing a role.")
    link = service.prepare(actor, body.model_dump(), idempotency_key(request))
    return write(request, lambda conn: service.create(conn, actor, link["id"]), status=201)


@router.get("/{tracked_id}")
def task(tracked_id: str, actor: Actor = Depends(SIGNED_IN)):
    return service.task(actor, tracked_id)


@router.post("/{tracked_id}:watch")
def watch(tracked_id: str, request: Request, actor: Actor = Depends(SIGNED_IN)):
    return write(request, lambda conn: service.watch(conn, actor, tracked_id))
