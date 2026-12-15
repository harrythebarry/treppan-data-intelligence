"""Datarooms (web/src/features/data/http/rooms.ts). Every route needs the `rooms` part; every one but the lists, opening
a room and the two choices then asks gate.py whether this person is a member whose access covers the room.

Rooms: GET, POST /rooms; GET, PATCH, DELETE /rooms/{id}; POST :restore, :read, :handover, :close, :reopen, :archive;
  GET /rooms/filing-options
Members: POST /rooms/{id}/members; DELETE /rooms/{id}/members/{person}; POST :restore
Thread: GET, POST /rooms/{id}/messages; PATCH, DELETE /rooms/{id}/messages/{message}; POST :restore, :check, /evidence
Decision: POST /rooms/{id}/decision; :agree, :disagree, :withdraw, :restore; GET /rooms/{id}/tasks
Live: GET /rooms/{id}/events, a stream of "something changed"
Meetings: GET /rooms/meeting-series; PUT, DELETE /rooms/{id}/meeting; GET /rooms/{id}/pre-read

Writes carry Idempotency-Key, and If-Match where the caller must have the present version. A message does not change the
version, so a lively room can still be closed.
"""

from typing import Literal

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import StreamingResponse
from starlette.concurrency import run_in_threadpool

from app.db import engine
from app.modules.figures.paging import page_of
from app.platform.access import needs, part
from app.platform.actor import Actor
from app.platform.errors import DataError
from app.platform.http import PageParams, if_match, paged, write

from . import checks, decisions, feed, series, service, thread
from . import schemas as s

router = APIRouter(tags=["rooms"])
ROOMS = needs(part("rooms"))


def read(fn, *args):
    with engine().connect() as conn:
        return fn(conn, *args)


def step(request: Request, actor: Actor, room_id: str, act):
    """A change to a room that answers the room."""
    def work(conn):
        act(conn)
        return service.present(conn, actor, room_id)
    return write(request, work)


# -- rooms: fixed paths first --------------------------------------------------------------------------------
@router.get("/rooms")
def rooms(view: Literal["mine", "department", "closed"] | None = Query(None), page: PageParams = Depends(),
          actor: Actor = Depends(ROOMS)):
    return page_of(service.listed(actor, view), page)


@router.post("/rooms", status_code=201)
def create(body: s.RoomIn, request: Request, actor: Actor = Depends(ROOMS)):
    return write(request, lambda c: service.create(c, actor, body), 201)


@router.get("/rooms/filing-options")
def filing_options(actor: Actor = Depends(ROOMS)):
    return service.filing_options()


@router.get("/rooms/meeting-series")
def meeting_series(page: PageParams = Depends(), actor: Actor = Depends(ROOMS)):
    return page_of(series.options(actor), page)


@router.get("/rooms/{room_id}")
def room(room_id: str, actor: Actor = Depends(ROOMS)):
    return read(service.get, actor, room_id)


@router.patch("/rooms/{room_id}")
def update(room_id: str, body: s.RoomPatch, request: Request, actor: Actor = Depends(ROOMS)):
    version = if_match(request)
    return write(request, lambda c: service.update(c, actor, room_id, body, version))


@router.delete("/rooms/{room_id}")
def remove(room_id: str, request: Request, actor: Actor = Depends(ROOMS)):
    version = if_match(request)
    return write(request, lambda c: service.remove(c, actor, room_id, version))


@router.post("/rooms/{room_id}:restore")
def restore(room_id: str, request: Request, actor: Actor = Depends(ROOMS)):
    return write(request, lambda c: service.restore(c, actor, room_id))


@router.post("/rooms/{room_id}:read")
def mark_read(room_id: str, request: Request, actor: Actor = Depends(ROOMS)):
    return write(request, lambda c: service.mark_read(c, actor, room_id))


@router.post("/rooms/{room_id}:handover")
def handover(room_id: str, body: s.Handover, request: Request, actor: Actor = Depends(ROOMS)):
    version = if_match(request)
    return write(request, lambda c: service.handover(c, actor, room_id, body.to, version))


@router.post("/rooms/{room_id}:close")
def close(room_id: str, body: s.Close, request: Request, actor: Actor = Depends(ROOMS)):
    version = if_match(request)
    answer = write(request, lambda c: service.close(c, actor, room_id, body, version))
    decisions.raise_for(actor, room_id)     # after the commit: the room is closed whether Brain answers or not
    return answer


@router.post("/rooms/{room_id}:reopen")
def reopen(room_id: str, request: Request, actor: Actor = Depends(ROOMS)):
    version = if_match(request)
    return write(request, lambda c: service.reopen(c, actor, room_id, version))


@router.post("/rooms/{room_id}:archive")
def archive(room_id: str, request: Request, actor: Actor = Depends(ROOMS)):
    version = if_match(request)
    return write(request, lambda c: service.archive(c, actor, room_id, version))


# -- members ----------------------------------------------------------------------------------------------------
@router.post("/rooms/{room_id}/members")
def add_member(room_id: str, body: s.MemberIn, request: Request, actor: Actor = Depends(ROOMS)):
    return write(request, lambda c: service.add_member(c, actor, room_id, body.person))


@router.delete("/rooms/{room_id}/members/{person}")
def remove_member(room_id: str, person: str, request: Request, actor: Actor = Depends(ROOMS)):
    return write(request, lambda c: service.remove_member(c, actor, room_id, person))


@router.post("/rooms/{room_id}/members/{person}:restore")
def restore_member(room_id: str, person: str, request: Request, actor: Actor = Depends(ROOMS)):
    return write(request, lambda c: service.restore_member(c, actor, room_id, person))


# -- the thread ----------------------------------------------------------------------------------------------------
@router.get("/rooms/{room_id}/messages")
def messages(room_id: str, page: PageParams = Depends(), actor: Actor = Depends(ROOMS)):
    after = page.after or [0]
    if len(after) != 1 or not isinstance(after[0], int) or after[0] < 0:
        raise DataError("invalid", "The cursor is not valid.")
    rows = read(thread.page, actor, room_id, after[0], page.limit)
    out = paged(rows, page.limit, key=lambda r: (r["n"],))
    return out | {"items": thread.show_all(actor, out["items"])}


@router.post("/rooms/{room_id}/messages", status_code=201)
def post(room_id: str, body: s.MessageIn, request: Request, actor: Actor = Depends(ROOMS)):
    return write(request, lambda c: thread.post(c, actor, room_id, body), 201)


@router.patch("/rooms/{room_id}/messages/{message_id}")
def edit(room_id: str, message_id: str, body: s.MessageEdit, request: Request, actor: Actor = Depends(ROOMS)):
    return write(request, lambda c: thread.edit(c, actor, room_id, message_id, body.text))


@router.delete("/rooms/{room_id}/messages/{message_id}")
def delete_message(room_id: str, message_id: str, request: Request, actor: Actor = Depends(ROOMS)):
    return write(request, lambda c: thread.delete(c, actor, room_id, message_id))


@router.post("/rooms/{room_id}/messages/{message_id}:restore")
def restore_message(room_id: str, message_id: str, request: Request, actor: Actor = Depends(ROOMS)):
    return write(request, lambda c: thread.restore(c, actor, room_id, message_id))


@router.post("/rooms/{room_id}/messages/{message_id}/evidence")
def add_evidence(room_id: str, message_id: str, body: s.EvidenceList, request: Request, actor: Actor = Depends(ROOMS)):
    return write(request, lambda c: thread.add_evidence(c, actor, room_id, message_id, body.evidence))


@router.post("/rooms/{room_id}/messages/{message_id}:check")
def check(room_id: str, message_id: str, request: Request, actor: Actor = Depends(ROOMS)):
    checks.model_ready()
    answer = write(request, lambda c: thread.check(c, actor, room_id, message_id))
    checks.queue(message_id)
    return answer


# -- the decision and its tasks ----------------------------------------------------------------------------------------
@router.post("/rooms/{room_id}/decision")
def propose(room_id: str, body: s.DecisionIn, request: Request, actor: Actor = Depends(ROOMS)):
    return step(request, actor, room_id, lambda c: decisions.propose(c, actor, room_id, body))


@router.post("/rooms/{room_id}/decision:agree")
def agree(room_id: str, request: Request, actor: Actor = Depends(ROOMS)):
    return step(request, actor, room_id, lambda c: decisions.answer(c, actor, room_id, True))


@router.post("/rooms/{room_id}/decision:disagree")
def disagree(room_id: str, body: s.Reason, request: Request, actor: Actor = Depends(ROOMS)):
    return step(request, actor, room_id, lambda c: decisions.answer(c, actor, room_id, False, body.reason))


@router.post("/rooms/{room_id}/decision:withdraw")
def withdraw(room_id: str, request: Request, actor: Actor = Depends(ROOMS)):
    return step(request, actor, room_id, lambda c: decisions.withdraw(c, actor, room_id))


@router.post("/rooms/{room_id}/decision:restore")
def restore_decision(room_id: str, request: Request, actor: Actor = Depends(ROOMS)):
    return step(request, actor, room_id, lambda c: decisions.restore(c, actor, room_id))


@router.get("/rooms/{room_id}/tasks")
def tasks(room_id: str, page: PageParams = Depends(), actor: Actor = Depends(ROOMS)):
    return page_of(read(service.tasks_of, actor, room_id), page)


# -- live ------------------------------------------------------------------------------------------------------------------
@router.get("/rooms/{room_id}/events")
async def events(room_id: str, actor: Actor = Depends(ROOMS)):
    await run_in_threadpool(feed.check, actor, room_id)
    return StreamingResponse(feed.stream(actor.id, room_id), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


# -- on a meeting --------------------------------------------------------------------------------------------------------------
@router.put("/rooms/{room_id}/meeting")
def set_meeting(room_id: str, body: s.Series, request: Request, actor: Actor = Depends(ROOMS)):
    version = if_match(request)
    return step(request, actor, room_id, lambda c: series.hold(c, actor, room_id, body, version))


@router.delete("/rooms/{room_id}/meeting")
def drop_meeting(room_id: str, request: Request, actor: Actor = Depends(ROOMS)):
    version = if_match(request)
    return step(request, actor, room_id, lambda c: series.leave(c, actor, room_id, version))


@router.get("/rooms/{room_id}/pre-read")
def pre_read(room_id: str, actor: Actor = Depends(ROOMS)):
    return series.preread(actor, room_id)
