"""The outbox (docs/ARCHITECTURE.md section 8) and the guard on words that leave the engine.

`emit(conn, ...)` writes an event in the caller's transaction; Brain claims and acknowledges
events through `/internal/v1/outbox:claim` and `:ack` (app.platform.internal). An event has a
stable id, so writing it twice keeps one.

`has_figure` and `without_figures` are the app's rule (web/src/features/data/access.ts): a
title holds a figure when it holds a digit. Python's `\\d` also counts other scripts' digits, so
the engine refuses at least what the app refuses.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable, Sequence
from datetime import timezone
from uuid import uuid4

from sqlalchemy import text

from app.platform.errors import DataError

DIGIT = re.compile(r"\d")
FIGURE = re.compile(r"(AED\s*)?\d[\d.,]*\s*(%|[KMB]\b)?", re.IGNORECASE)
CHANNELS = ("app", "email", "whatsapp")
MAX_TEXT = 300


def has_figure(words: str) -> bool:
    """Whether words carry a figure: digits, a percentage or an amount."""
    return bool(DIGIT.search(words or ""))


def without_figures(words: str) -> str:
    """Words with their figures taken out: "Raise collections to 90%" -> "Raise collections to"."""
    return re.sub(r"\s+", " ", FIGURE.sub("", words or "")).strip()


def guard_words(*texts: str | None, field: str = "title") -> None:
    """Refuse words that leave the engine (titles, task text, notification text) holding a
    figure: 422 figure_in_title."""
    for words in texts:
        if words and has_figure(words):
            raise DataError("figure_in_title",
                            f"The {field} carries a figure. Use names and directions only.")


def guard_link(link: str | None) -> None:
    """A link is an app path with ids only: no query string, no fragment, no figure."""
    if link is None:
        return
    if not link.startswith("/data/") or "?" in link or "#" in link or "//" in link:
        raise DataError("invalid", "A link is an app path under /data/ with no query.")
    if not _ids_only(link):
        raise DataError("figure_in_title", "A link carries ids only, never a figure.")


def _ids_only(link: str) -> bool:
    """Digits in a link are allowed only inside ids (a uuid, or a token with letters)."""
    for segment in link.split("/"):
        if DIGIT.search(segment) and not re.search(r"[A-Za-z]", segment):
            return False
    return True


def event_id() -> str:
    return "evt_" + uuid4().hex


def emit(conn, type_: str, to: Sequence[str], object_type: str, object_id, words: str,
         link: str | None = None, channels: Iterable[str] = ("app",), bundle: bool = True,
         id_: str | None = None) -> str:
    """Write one outbox event in the caller's transaction. Returns its id. A repeat of the same
    id is ignored."""
    if not type_ or "." not in type_:
        raise ValueError("an event type reads like 'signal.escalated'")
    recipients = [str(p) for p in to]
    if not recipients:
        raise DataError("invalid", "An event goes to at least one person.")
    channels = list(channels)
    if not channels or set(channels) - set(CHANNELS):
        raise DataError("invalid", "Channels are app, email and whatsapp.")
    if not words or len(words) > MAX_TEXT:
        raise DataError("invalid", "An event has words, at most 300 characters.")
    guard_words(words, field="text")
    guard_link(link)
    identifier = id_ or event_id()
    conn.execute(text(
        """INSERT INTO di.outbox(id,type,recipients,object,text,link,channels,bundle)
           VALUES(:id,:type,CAST(:to AS jsonb),CAST(:object AS jsonb),:text,:link,
                  CAST(:channels AS jsonb),:bundle) ON CONFLICT(id) DO NOTHING"""),
        {"id": identifier, "type": type_, "to": json.dumps(recipients),
         "object": json.dumps({"type": object_type, "id": str(object_id)}), "text": words,
         "link": link, "channels": json.dumps(channels), "bundle": bundle})
    return identifier


def present(row) -> dict:
    return {"id": row["id"], "type": row["type"],
            "at": row["at"].astimezone(timezone.utc).isoformat().replace("+00:00", "Z"), "to": row["recipients"],
            "object": row["object"], "text": row["text"], "link": row["link"],
            "channels": row["channels"], "bundle": row["bundle"]}


def claim(conn, limit: int = 50, lease_seconds: int = 60) -> list[dict]:
    """Claim up to `limit` unacknowledged events whose lease is free. Two claimers never get
    the same event inside a lease; an unacknowledged event is offered again after it."""
    rows = conn.execute(text(
        """UPDATE di.outbox o SET claim_token=gen_random_uuid(),
               claimed_until=now() + make_interval(secs => :lease), attempts=o.attempts+1
           WHERE o.id IN (SELECT id FROM di.outbox WHERE acked_at IS NULL
                          AND (claimed_until IS NULL OR claimed_until < now())
                          ORDER BY at, id LIMIT :limit FOR UPDATE SKIP LOCKED)
           RETURNING o.*"""), {"limit": limit, "lease": lease_seconds}).mappings().all()
    return [present(r) for r in sorted(rows, key=lambda r: (r["at"], r["id"]))]


def ack(conn, ids: Sequence[str]) -> int:
    """Acknowledge delivered events. Acknowledging twice is harmless."""
    return conn.execute(text(
        """UPDATE di.outbox SET acked_at=now() WHERE id = ANY(:ids) AND acked_at IS NULL"""),
        {"ids": list(ids)}).rowcount
