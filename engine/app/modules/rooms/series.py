"""A room held on a meeting series, and its pre-read.

The series comes from Brain; Brain does not say when a series meets next, so the room's owner gives the time and how
often it repeats. Two hours before each meeting the pre-read is cut: the load everybody will look at, how far the thread
had come, and the decision on the table. It keeps no figure: each reader's pre-read is drawn from their own access.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import text

from app.brain import BrainError, BrainForbidden, BrainUnavailable, brain
from app.db import all_rows, engine, one
from app.modules.figures import service as figures
from app.platform import audit
from app.platform.actor import Actor
from app.platform.errors import DataError

from . import gate, notices
from .settings import PREREAD_HOURS


def options(actor: Actor) -> list[dict]:
    """The meeting series this person is in, as Brain answers for them."""
    try:
        return [{"id": s.id, "name": s.name} for s in brain().meeting_series(actor.id)]
    except BrainForbidden:
        return []
    except (BrainError, BrainUnavailable) as error:
        raise DataError("data_unavailable", "Brain did not answer, so your meetings cannot be listed. Try again in a "
                                            "moment.") from error


def hold(conn, actor: Actor, room_id: str, body, version: int) -> None:
    room = gate.room(conn, actor, room_id, lock=True, change=True, own="put it on a meeting")
    gate.same_version(room, version)
    at = body.meetsAt if body.meetsAt.tzinfo else body.meetsAt.replace(tzinfo=timezone.utc)
    if at <= datetime.now(timezone.utc):
        raise DataError("invalid", "Choose a time that has not passed.")
    if at > datetime.now(timezone.utc) + timedelta(days=366):
        raise DataError("invalid", "Choose a time within a year.")
    series = next((s for s in options(actor) if s["id"] == body.series), None)
    if series is None:
        raise DataError("not_found", "No such meeting series, or you are not in it.")
    gate.touch(conn, room_id, version=True, series_id=series["id"], series_name=series["name"][:200], meets_at=at,
               repeat_days=body.everyDays)
    audit.record(conn, "room.meeting_set", "room", room_id, after={"series": series["id"], "everyDays": body.everyDays})


def leave(conn, actor: Actor, room_id: str, version: int) -> None:
    room = gate.room(conn, actor, room_id, lock=True, change=True, own="take it off its meeting")
    gate.same_version(room, version)
    if room["series_id"] is None:
        raise DataError("not_found", "The room is not on a meeting.")
    gate.touch(conn, room_id, version=True, series_id=None, series_name=None, meets_at=None, repeat_days=None)
    audit.record(conn, "room.meeting_removed", "room", room_id, before={"series": room["series_id"]})


def cut_due() -> int:
    """Cut the pre-read of every meeting within two hours, tell the members, and move on to the next meeting once this
    one has begun. Run on the clock."""
    due = all_rows("""SELECT id FROM di.rooms_rooms r WHERE deleted_at IS NULL AND closed_at IS NULL AND meets_at IS NOT NULL
                        AND meets_at <= now() + make_interval(hours => :h) AND (meets_at <= now() OR NOT EXISTS (
                            SELECT 1 FROM di.rooms_prereads p WHERE p.room_id=r.id AND p.meets_at=r.meets_at))""",
                   {"h": PREREAD_HOURS})
    for row in due:
        with engine().begin() as conn:
            room = gate.row(conn, row["id"], lock=True)
            if room is None or room["meets_at"] is None or room["closed_at"] or room["deleted_at"]:
                continue
            now = datetime.now(timezone.utc)
            if room["meets_at"] > now:
                cut(conn, room)
                continue
            following, every = room["meets_at"], room["repeat_days"]
            while every and following <= now:
                following += timedelta(days=every)
            # A meeting that does not repeat is over: the room goes on without one.
            gate.touch(conn, room["id"], version=True, **({"meets_at": following} if every else {
                "series_id": None, "series_name": None, "meets_at": None, "repeat_days": None}))
    return len(due)


def cut(conn, room) -> None:
    pub = figures.active_load()
    last = conn.execute(text("SELECT COALESCE(max(n),0) FROM di.rooms_messages WHERE room_id=:r AND NOT held"),
                        {"r": room["id"]}).scalar_one()
    decision = conn.execute(text("""SELECT id FROM (SELECT * FROM di.rooms_decisions WHERE room_id=:r ORDER BY n DESC LIMIT 1) d
                                    WHERE withdrawn_at IS NULL"""), {"r": room["id"]}).scalar()
    fresh = conn.execute(text("""INSERT INTO di.rooms_prereads(room_id,meets_at,publication_id,last_n,decision_id)
                                 VALUES(:r,:m,:p,:n,:d) ON CONFLICT DO NOTHING"""),
                         {"r": room["id"], "m": room["meets_at"], "p": pub["id"], "n": last, "d": decision}).rowcount
    if fresh:
        notices.add(conn, room["id"], "preread", f"{room['id']}-{int(room['meets_at'].timestamp())}")
        gate.touch(conn, room["id"])


def preread(actor: Actor, room_id: str) -> dict:
    """The newest pre-read, drawn for this reader on the load it was cut on."""
    from . import decisions, thread

    with engine().connect() as conn:
        room = gate.room(conn, actor, room_id)
        held = one("SELECT * FROM di.rooms_prereads WHERE room_id=:r ORDER BY meets_at DESC LIMIT 1", {"r": room_id}, conn)
        if held is None:
            raise DataError("not_found", "No pre-read has been cut yet.")
        before = one("SELECT last_n FROM di.rooms_prereads WHERE room_id=:r AND meets_at < :m ORDER BY meets_at DESC LIMIT 1",
                     {"r": room_id, "m": held["meets_at"]}, conn)
        rows = all_rows("""SELECT * FROM di.rooms_messages WHERE room_id=:r AND n > :a AND n <= :b AND deleted_at IS NULL
                             AND NOT held ORDER BY n DESC LIMIT 5""",
                        {"r": room_id, "a": before["last_n"] if before else 0, "b": held["last_n"]}, conn)
        every = decisions.of_rooms([room_id], conn).get(room_id, [])
    decision = next((d for d in every if d["id"] == held["decision_id"] and not d["withdrawn_at"]), None)
    pub = figures.active_load(str(held["publication_id"]))
    figure = figures.figure(actor, room["kpi"], room["slice"], load=str(pub["id"]))
    return {"room": room_id, "meetsAt": held["meets_at"], "cutAt": held["cut_at"], "load": figure["load"], "figure": figure,
            "messages": thread.show_all(actor, list(reversed(rows))),
            "decision": decisions.show(actor, decision) if decision else None}
