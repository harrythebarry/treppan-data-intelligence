"""What members are told: a proposed decision, closing, reopening, an invitation, a pre-read, and new messages once a day
a room. Each goes through the one door for data news (lens.attention.tell), so a person hears of five things a day at
most, and each names the room and never what was said.

A notice is written with the change it is about and sent on the clock, after asking again whether the person may still
open the room: somebody removed, or whose access narrowed, is told nothing.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Iterable

from sqlalchemy import text

from app.db import all_rows, engine
from app.modules.lens import attention
from app.modules.lens.words import plain
from app.platform.people import actor_for_person

from . import gate
from .settings import rooms_settings

logger = logging.getLogger(__name__)
WORDS = {  # kind: (words, severity, can act, tone, label)
    "decision": ("A decision is proposed in “{}”: agree or disagree", 1, True, "amber", "Decision"),
    "preread": ("The pre-read for “{}” is ready", 2, False, "blue", "Pre-read"),
    "invited": ("You were invited to “{}”", 2, True, "blue", "Invited"),
    "closed": ("“{}” was closed with an outcome", 2, False, "green", "Closed"),
    "reopened": ("“{}” was reopened", 3, False, "blue", "Reopened"),
    "messages": ("New messages in “{}”", 3, False, "blue", "Room"),
}
EMAILED = ("decision", "invited", "preread")


def add(conn, room_id: str, kind: str, key: str, *, but: str | None = None, to: Iterable[str] | None = None) -> None:
    """Note that members are to be told. `key` names the event, so the same one is told once."""
    conn.execute(text("""INSERT INTO di.rooms_notices(id,room_id,person,kind)
                         SELECT :k || ':' || person, room_id, person, :kind FROM di.rooms_members
                         WHERE room_id=:r AND removed_at IS NULL AND person IS DISTINCT FROM :but
                           AND (:everybody OR person = ANY(:to))
                         ON CONFLICT (id) DO NOTHING"""),
                 {"k": f"room.{kind}:{key}", "kind": kind, "r": room_id, "but": but, "everybody": to is None,
                  "to": list(to or [])})


def item(kind: str, key: str, room) -> attention.Item:
    words, severity, can_act, tone, label = WORDS[kind]
    # A title may hold a KPI's own name, and that a number ("over 90 days"): it is spelled out on the way out.
    return attention.Item(key, f"room.{kind}", "room", room["id"], words.format(plain(room["title"])[:200]),
                          f"/data/rooms/{room['id']}", severity, can_act, tone, label,
                          ("app", "email") if kind in EMAILED else ("app",))


def send() -> int:
    """Tell people what is waiting, each only of a room they may open now. Run on the clock."""
    waiting = all_rows("SELECT * FROM di.rooms_notices WHERE settled_at IS NULL ORDER BY at, id LIMIT 200")
    quiet = rooms_settings().digest_after_minutes
    digests = all_rows("""SELECT m.room_id, m.person FROM di.rooms_members m JOIN di.rooms_rooms r ON r.id=m.room_id
        WHERE m.removed_at IS NULL AND r.deleted_at IS NULL
          AND (m.digested_at IS NULL OR m.digested_at < now() - interval '20 hours')
          AND EXISTS (SELECT 1 FROM di.rooms_messages x WHERE x.room_id=m.room_id AND x.author<>m.person AND NOT x.held
                        AND x.deleted_at IS NULL AND x.shown_at > GREATEST(m.read_at, m.digested_at)
                        AND x.shown_at < now() - make_interval(mins => :q)) ORDER BY m.room_id, m.person LIMIT 200""",
                       {"q": quiet})
    actors, told = {}, 0
    for person in dict.fromkeys([n["person"] for n in waiting] + [d["person"] for d in digests]):
        try:
            actors[person] = actor_for_person(person)
        except Exception:       # Brain is away: they are told when it can say who they are
            logger.info(json.dumps({"event": "room_notices_wait_for_brain"}))
    for n in waiting:
        if n["person"] in actors:
            with engine().begin() as conn:
                held = conn.execute(text("SELECT settled_at FROM di.rooms_notices WHERE id=:i FOR UPDATE"), {"i": n["id"]}).first()
                if held is None or held[0] is not None:
                    continue
                room = gate.row(conn, n["room_id"])
                if gate.refusal(conn, actors[n["person"]], room) is None and still_so(conn, n, room):
                    told += len(attention.tell(conn, n["person"], [item(n["kind"], n["id"].rsplit(":", 1)[0], room)]))
                conn.execute(text("UPDATE di.rooms_notices SET settled_at=now() WHERE id=:i"), {"i": n["id"]})
    for d in digests:
        if d["person"] in actors:
            with engine().begin() as conn:
                room = gate.row(conn, d["room_id"])
                if gate.refusal(conn, actors[d["person"]], room) is None:
                    key = f"room.messages:{room['id']}:{attention.today().isoformat()}"
                    told += len(attention.tell(conn, d["person"], [item("messages", key, room)]))
                conn.execute(text("UPDATE di.rooms_members SET digested_at=now() WHERE room_id=:r AND person=:p"),
                             {"r": d["room_id"], "p": d["person"]})
    return told


def still_so(conn, notice, room) -> bool:
    """A decision withdrawn, or a room opened again, before anybody was told is not news any more."""
    if notice["kind"] == "decision":
        return room["state"] == "decision_proposed" and conn.execute(
            text("SELECT 1 FROM di.rooms_decisions WHERE id=:d AND withdrawn_at IS NULL AND recorded_at IS NULL"),
            {"d": notice["id"].split(":")[1]}).first() is not None
    if notice["kind"] == "closed":
        return room["state"] in gate.CLOSED
    if notice["kind"] == "reopened":
        return room["state"] not in gate.CLOSED
    return True


def read(conn, actor_id: str, room_id: str) -> None:
    """They opened the room: an invitation, a closing or a reopening needs no more telling. A decision still does."""
    conn.execute(text("""UPDATE di.rooms_notices SET settled_at=now() WHERE room_id=:r AND person=:p AND settled_at IS NULL
                         AND kind<>'decision'"""), {"r": room_id, "p": actor_id})
