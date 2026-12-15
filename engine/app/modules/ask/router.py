"""Ask (web/src/features/data/ask.repository.ts). Open to everybody signed in: an answer is computed with the asker's own
access, so there is no part to hold. An answer belongs to its asker; to anybody else it is `not_found`.

POST /ask                     a question, with the page's context. `Accept: application/json` answers the card (200), or
                              {id, status: "working"} (202) when the planner needs longer. `Accept: application/x-ndjson`
                              streams one JSON object a line: stage, partial, wait, then answer or error.
GET  /ask/suggestions         questions this person can ask here
GET  /ask/answers/{id}        one's own answer: the card (200), or {id, status: "working"} (202)
GET  /ask/answers/{id}/reference   what an assistant keeps in place of the card; it holds no figure
POST /ask/tiles               the tiles a sentence names, by code alone
POST /mcp                     the read-only door for assistants (app/mcp)

A question with no answer is `invalid` with `current.options`: questions that do have one.
"""

from __future__ import annotations

import asyncio
import json
import time

from fastapi import APIRouter, Depends, Query, Request
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse, StreamingResponse

from app.mcp.router import router as mcp
from app.platform.access import needs, signed_in
from app.platform.actor import Actor
from app.platform.errors import DataError
from app.platform.http import idempotency_key

from . import cards, service
from .schemas import ID, AskContext, AskIn, SentenceIn
from .settings import ask_settings

router = APIRouter(tags=["ask"])
router.include_router(mcp)
SIGNED_IN = needs(signed_in())
PATIENCE = 12            # seconds a plain request waits before it is told the answer is still being worked out
NDJSON = "application/x-ndjson"


def _card(row: dict, card: dict | None) -> JSONResponse:
    if card is None:
        return JSONResponse({"id": row["id"], "status": "working"}, 202)
    return JSONResponse(jsonable_encoder(card))


@router.post("/ask")
def ask(body: AskIn, request: Request, actor: Actor = Depends(SIGNED_IN)):
    context = body.context.model_dump(exclude_none=True) if body.context else {}
    row = service.ask(actor, body.question, context, key=idempotency_key(request))
    accept = request.headers.get("accept") or ""
    if NDJSON in accept or "text/event-stream" in accept:
        return StreamingResponse(_lines(actor, row), media_type=NDJSON,
                                 headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})
    return _card(row, service.wait(actor, row, PATIENCE))


async def _lines(actor: Actor, row: dict):
    """One JSON object a line. A refusal that comes after the stream began is a line of its own."""
    def line(**what) -> str:
        return json.dumps(jsonable_encoder(what), ensure_ascii=False) + "\n"

    after, until, last = 0, time.monotonic() + ask_settings().wait_seconds, time.monotonic()
    yield line(type="stage", stage="reading", id=row["id"])
    while True:
        try:
            card = await asyncio.to_thread(service.settled, actor, row)
            news = [] if row["job_id"] is None else (await asyncio.to_thread(service.partial, row, after))
        except DataError as error:
            yield line(type="error", code=error.code, detail=error.detail, current=error.current)
            return
        if news:
            after, parts = news
            for part in parts:
                last = time.monotonic()
                yield line(**part)
        if card is not None:
            yield line(type="answer", answer=card)
            return
        if time.monotonic() > until:
            yield line(type="working", id=row["id"])
            return
        if time.monotonic() - last > 8:
            last = time.monotonic()
            yield line(type="wait")
        await asyncio.sleep(0.3)


@router.get("/ask/suggestions")
def suggestions(board: str | None = Query(None, pattern=ID), widget: str | None = Query(None, pattern=ID),
                room: str | None = Query(None, pattern=ID), case: str | None = Query(None, pattern=ID),
                actor: Actor = Depends(SIGNED_IN)):
    context = AskContext(board=board, widget=widget, room=room, case=case).model_dump(exclude_none=True)
    return {"items": service.suggestions(actor, context), "next": None}


@router.get("/ask/answers/{answer_id}")
def answer(answer_id: str, actor: Actor = Depends(SIGNED_IN)):
    row = service.own(actor, answer_id)
    return _card(row, service.settled(actor, row))


@router.get("/ask/answers/{answer_id}/reference")
def reference(answer_id: str, actor: Actor = Depends(SIGNED_IN)):
    card = service.answer(actor, answer_id)
    if card is None:
        raise DataError("invalid", "The answer is still being worked out.")
    return cards.reference(card)


@router.post("/ask/tiles")
def tiles(body: SentenceIn, request: Request, actor: Actor = Depends(SIGNED_IN)):
    """Reads nothing but names. A tile made twice from the same words is the same tile, so a repeat is harmless."""
    idempotency_key(request)
    if actor.previewing:
        raise DataError("forbidden", "Nothing can be changed while previewing a role.")
    return service.tiles_from_sentence(actor, body.sentence)
