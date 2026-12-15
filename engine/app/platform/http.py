"""Helpers for product API routes: idempotent writes, `If-Match` versions, cursor pages.

A write route looks like this (see harness/skills/add-a-route.md):

    @router.post("/boards", status_code=201)
    def create(body: BoardIn, request: Request, actor: Actor = Depends(needs(part("boards")))):
        def work(conn):
            row = ...insert...
            audit.record(conn, "board.created", "board", row["id"], after=row)
            return present(row)
        return write(request, work, status=201)

`write` requires `Idempotency-Key`, runs `work` in one transaction with the key's reservation,
the audit and any outbox event, and answers a repeat of the same key with the stored answer. The
stored answer holds what its author could see then, so it is kept back once their access changed.
"""

from __future__ import annotations

import base64
import hashlib
import json
from collections.abc import Callable, Sequence
from typing import Any

from fastapi import Query, Request
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.platform.actor import current_actor
from app.platform.errors import DataError

MAX_KEY = 200
REPLAY_HEADER = "Idempotent-Replayed"


# -- Idempotency-Key ----------------------------------------------------------------------
def idempotency_key(request: Request) -> str:
    key = (request.headers.get("idempotency-key") or "").strip()
    if not key:
        raise DataError("invalid", "Send an Idempotency-Key with every change.")
    if len(key) > MAX_KEY:
        raise DataError("invalid", "The Idempotency-Key is too long.")
    return key


def request_hash(method: str, path: str, query: str, body: bytes) -> str:
    digest = hashlib.sha256()
    for part in (method.upper(), path, query):
        digest.update(part.encode() + b"\0")
    digest.update(body or b"")
    return digest.hexdigest()


def reserve(conn, actor_id: str, key: str, method: str, path: str, fingerprint: str):
    """Reserve a key for this actor. Returns the stored (status, body) of an earlier call with
    the same key, or None when this call is the first."""
    inserted = conn.execute(text(
        """INSERT INTO di.idempotency(actor,key,method,path,request_hash)
           VALUES(:a,:k,:m,:p,:h) ON CONFLICT(actor,key) DO NOTHING RETURNING key"""),
        {"a": actor_id, "k": key, "m": method.upper(), "p": path, "h": fingerprint}).first()
    if inserted:
        return None
    row = conn.execute(text(
        """SELECT method,path,request_hash,status,body FROM di.idempotency
           WHERE actor=:a AND key=:k FOR UPDATE"""), {"a": actor_id, "k": key}).mappings().one()
    said, _, could = row["request_hash"].partition(":")
    asked, _, can = fingerprint.partition(":")
    if said == asked and could != can:
        raise DataError("out_of_scope", "This change was made, and your access has changed since. "
                                        "Open the page again to see it.")
    if said != asked:
        raise DataError("invalid", "This Idempotency-Key was used for a different change.")
    if row["status"] is None:
        raise DataError("invalid", "This change is still being made. Try again shortly.",
                        status=409)
    return row["status"], row["body"]


def remember(conn, actor_id: str, key: str, status: int, body: Any) -> None:
    conn.execute(text(
        """UPDATE di.idempotency SET status=:s, body=CAST(:b AS jsonb)
           WHERE actor=:a AND key=:k"""),
        {"a": actor_id, "k": key, "s": status, "b": json.dumps(body)})


def write(request: Request, work: Callable, status: int = 200) -> JSONResponse:
    """Run one idempotent write: `work(conn)` returns the answer body; it runs in the same
    transaction as the key's reservation, so a failure leaves no trace and a retry runs again."""
    from app.db import engine

    actor = current_actor()
    if actor.previewing:
        raise DataError("forbidden", "Nothing can be changed while previewing a role.")
    key = idempotency_key(request)
    body = getattr(request.state, "body", None)
    if body is None:
        body = b""
    fingerprint = request_hash(request.method, request.url.path, request.url.query, body) + f":{actor.access_hash}"
    with engine().begin() as conn:
        stored = reserve(conn, actor.id, key, request.method, request.url.path, fingerprint)
        if stored is not None:
            return JSONResponse(status_code=stored[0], content=stored[1],
                                headers={REPLAY_HEADER: "true"})
        result = jsonable_encoder(work(conn))
        remember(conn, actor.id, key, status, result)
    return JSONResponse(status_code=status, content=result)


def purge_idempotency(conn, older_than_hours: int = 24) -> int:
    return conn.execute(text(
        "DELETE FROM di.idempotency WHERE created_at < now() - make_interval(hours => :h)"),
        {"h": older_than_hours}).rowcount


# -- If-Match -----------------------------------------------------------------------------
def if_match(request: Request) -> int:
    """The version an update or delete is for: `If-Match: 7` (quotes and W/ accepted)."""
    raw = (request.headers.get("if-match") or "").strip()
    if raw.startswith("W/"):
        raw = raw[2:]
    raw = raw.strip('"')
    if not raw:
        raise DataError("invalid", "Send If-Match with the version you are changing.",
                        status=428)
    try:
        version = int(raw)
    except ValueError:
        raise DataError("invalid", "If-Match must be a version number.") from None
    if version < 1:
        raise DataError("invalid", "If-Match must be a version number.")
    return version


def check_version(current: dict | None, expected: int, present: Callable | None = None):
    """Raise not_found when there is no object, version_conflict (with `current`) when its
    version is not the one expected."""
    if current is None:
        raise DataError("not_found")
    if current["version"] != expected:
        shown = present(current) if present else current
        raise DataError("version_conflict", "Someone changed it first.",
                        current=jsonable_encoder(shown))
    return current


# -- cursor pages -------------------------------------------------------------------------
DEFAULT_LIMIT = 50
MAX_LIMIT = 200


class PageParams:
    """`?cursor=&limit=` as a dependency: `page: PageParams = Depends()`."""

    def __init__(self, cursor: str | None = Query(None, max_length=500),
                 limit: int = Query(DEFAULT_LIMIT, ge=1, le=MAX_LIMIT)):
        self.cursor = cursor or None
        self.limit = limit

    @property
    def after(self) -> list | None:
        return decode_cursor(self.cursor)


def encode_cursor(values: Sequence) -> str:
    raw = json.dumps(jsonable_encoder(list(values)), separators=(",", ":")).encode()
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def decode_cursor(cursor: str | None) -> list | None:
    if not cursor:
        return None
    try:
        padded = cursor + "=" * (-len(cursor) % 4)
        values = json.loads(base64.urlsafe_b64decode(padded.encode()))
    except (ValueError, TypeError):
        raise DataError("invalid", "The cursor is not valid.") from None
    if not isinstance(values, list):
        raise DataError("invalid", "The cursor is not valid.")
    return values


def paged(rows: Sequence, limit: int, key: Callable[[Any], Sequence],
          present: Callable[[Any], Any] | None = None) -> dict:
    """A page from rows fetched with `LIMIT limit + 1` after the cursor's key, in key order:
    `{"items": [...], "next": "<cursor>" | None}`."""
    rows = list(rows)
    more = len(rows) > limit
    rows = rows[:limit]
    items = [present(r) if present else r for r in rows]
    return {"items": items, "next": encode_cursor(key(rows[-1])) if more and rows else None}
