"""The live feed of a room (GET /rooms/{id}/events), over the forwarder as a stream of server-sent events.

It carries no content: `open` and `change` say only how far the room has come (`seq`), and the app reads the room again
through the ordinary routes, with the reader's own access. So nothing can leak through the feed that the routes refuse.

Whether the person may still read the room is asked again before every send and on every beat: membership from the
database, and their access built anew from who Brain says they are. When the answer is no the stream says `end` with the
reason and closes. When Brain cannot be asked it closes too, and the app tries again.

Every open stream of this process shares one look at the database a second.
"""

from __future__ import annotations

import asyncio
import json
import time
import weakref
from collections.abc import AsyncIterator

from app.db import all_rows, engine, one
from app.platform.actor import Actor
from app.platform.errors import DataError
from app.platform.people import actor_for_person

from . import gate
from .settings import rooms_settings

REASONS = {"not_found": "deleted", "forbidden": "removed", "out_of_scope": "access"}


def look(room_ids: list[str]) -> dict[str, tuple]:
    """Where each room stands: its own changes, its tasks' states, and the load everybody reads."""
    active = one("SELECT publication_id AS id FROM ops.active_publication WHERE singleton")
    rows = all_rows("""SELECT r.id, r.seq, r.deleted_at, (SELECT max(t.updated_at) FROM di.tasks_links t WHERE t.room=r.id) AS tasks
                       FROM di.rooms_rooms r WHERE r.id = ANY(:ids)""", {"ids": room_ids})
    return {r["id"]: (r["seq"], r["deleted_at"], r["tasks"], active and active["id"]) for r in rows}


class Hub:
    """The streams of one event loop. A look is shared by all who ask within the same second."""

    def __init__(self) -> None:
        self.rooms: dict[str, int] = {}
        self.lock = asyncio.Lock()
        self.at = -1.0
        self.seen: dict[str, tuple] = {}

    def join(self, room_id: str) -> None:
        self.rooms[room_id] = self.rooms.get(room_id, 0) + 1
        self.at = -1.0

    def leave(self, room_id: str) -> None:
        self.rooms[room_id] -= 1
        if not self.rooms[room_id]:
            del self.rooms[room_id]

    async def where(self, room_id: str) -> tuple | None:
        async with self.lock:
            if time.monotonic() - self.at >= rooms_settings().feed_look_seconds * 0.9:
                self.seen = await asyncio.to_thread(look, list(self.rooms))
                self.at = time.monotonic()
        return self.seen.get(room_id)


_hubs: weakref.WeakKeyDictionary = weakref.WeakKeyDictionary()


def hub() -> Hub:
    loop = asyncio.get_running_loop()
    if loop not in _hubs:
        _hubs[loop] = Hub()
    return _hubs[loop]


def refusal(person: str, room_id: str) -> str | None:
    """Why this person may not go on reading the room, asked afresh; None when they may."""
    try:
        actor = actor_for_person(person)
    except Exception:
        return "unavailable"
    with engine().connect() as conn:
        return REASONS.get(gate.refusal(conn, actor, gate.row(conn, room_id)) or "")


def event(name: str, **data) -> str:
    return f"event: {name}\ndata: {json.dumps(data)}\n\n"


def check(actor: Actor, room_id: str) -> None:
    if actor.previewing:
        raise DataError("forbidden", "A preview shows the room as it is now, without following it.")
    with engine().connect() as conn:
        gate.room(conn, actor, room_id)


async def stream(person: str, room_id: str) -> AsyncIterator[str]:
    cfg, streams = rooms_settings(), hub()
    streams.join(room_id)
    started = beat = time.monotonic()
    last: object = None
    try:
        while time.monotonic() - started < cfg.feed_life_seconds:
            at = await streams.where(room_id)
            now = time.monotonic()
            changed, due = at != last, now - beat >= cfg.feed_beat_seconds
            if changed or due:
                # Asked after the look, so a removal that came with this change is seen.
                why = await asyncio.to_thread(refusal, person, room_id)
                if why:
                    yield event("end", reason=why)
                    return
                if changed:
                    yield event("open" if last is None else "change", seq=at[0] if at else 0)
                else:
                    yield ": here\n\n"
                last, beat = at, now
            await asyncio.sleep(cfg.feed_look_seconds)
        yield event("end", reason="time")
    finally:
        streams.leave(room_id)
