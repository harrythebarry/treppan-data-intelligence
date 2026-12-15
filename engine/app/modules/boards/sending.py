"""Scheduled sending: a board, or the weekly brief, as a link and a summary in names and directions.

A person subscribes themselves. Each minute the worker looks for what is due and queues one job per sending; the job
reads the figures as that person, with their access as it is then, and writes one event to the outbox. The event says
which figures went up or down, never by how much, and links to the app. Brain delivers it.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import text

from app.db import engine
from app.jobs import submit
from app.modules.figures import service as figures
from app.platform import audit, lifecycle, outbox
from app.platform.actor import Actor, acting_as, current_actor
from app.platform.errors import DataError
from app.platform.job_kinds import register_job
from app.platform.people import actor_for_person
from app.platform.schedule import register

from . import places, service, tiles
from .store import row, rows

KIND = "board_send"
ZONE = ZoneInfo("Asia/Dubai")
WORKING_WEEK_STARTS = 0         # Monday
MOST_SAID = 5
MOST_DUE = 200
TEXT = 300


def next_at(cadence: str, hour: int, weekday: int | None, after: datetime) -> datetime:
    """The first sending after a moment: daily, weekly on a weekday, or on the first of a month, at an hour in Dubai."""
    local = after.astimezone(ZONE)
    at = local.replace(hour=hour, minute=0, second=0, microsecond=0)
    if cadence == "daily":
        at += timedelta(days=0 if at > local else 1)
    elif cadence == "weekly":
        at += timedelta(days=((weekday or 0) - at.weekday()) % 7)
        if at <= local:
            at += timedelta(days=7)
    else:
        at = at.replace(day=1)
        if at <= local:
            at = (at + timedelta(days=32)).replace(day=1)
    return at.astimezone(UTC)


def present(r: dict) -> dict:
    out = {"id": r["id"], "kind": r["kind"], "cadence": r["cadence"], "hour": r["hour"], "channels": r["channels"],
           "status": r["status"], "nextAt": r["next_at"], "version": r["version"]}
    for key, column in (("board", "board_id"), ("weekday", "weekday"), ("lastAt", "last_at"),
                        ("reason", "stopped_reason")):
        if r[column] is not None:
            out[key] = r[column]
    return out


def subscriptions(actor: Actor) -> list[dict]:
    with engine().connect() as conn:
        return [present(r) for r in rows(conn, """SELECT * FROM di.boards_subscriptions WHERE created_by=:me
                                                  AND deleted_at IS NULL ORDER BY kind DESC, created_at""",
                                         me=actor.id)]


def subscribe(conn, actor: Actor, board_id: str | None, cadence: str, hour: int, weekday: int | None,
              channels: list[str]) -> dict:
    """Start, or change, the person's own sending of a board; with no board, their weekly brief."""
    if board_id:
        service.board(actor, board_id, conn)
    else:
        cadence = "weekly"
    weekday = (WORKING_WEEK_STARTS if weekday is None else weekday) if cadence == "weekly" else None
    channels = [c for c in outbox.CHANNELS if c in channels] or ["app"]
    values = {"me": actor.id, "kind": "board" if board_id else "weekly_brief", "b": board_id, "c": cadence,
              "w": weekday, "h": hour, "ch": json.dumps(channels),
              "n": next_at(cadence, hour, weekday, datetime.now(UTC))}
    held = row(conn, """SELECT * FROM di.boards_subscriptions WHERE created_by=:me AND kind=:kind
                        AND COALESCE(board_id, '')=COALESCE(:b, '') AND deleted_at IS NULL FOR UPDATE""",
               me=actor.id, kind=values["kind"], b=board_id)
    if held:
        after = row(conn, """UPDATE di.boards_subscriptions SET cadence=:c, weekday=:w, hour=:h,
                             channels=CAST(:ch AS jsonb), next_at=:n, status='on', stopped_reason=NULL,
                             version=version+1, updated_at=now() WHERE id=:id RETURNING *""",
                    id=held["id"], **{k: values[k] for k in ("c", "w", "h", "ch", "n")})
    else:
        after = row(conn, """INSERT INTO di.boards_subscriptions(kind, board_id, cadence, weekday, hour, channels,
                                                                  next_at, created_by)
                             VALUES(:kind, :b, :c, :w, :h, CAST(:ch AS jsonb), :n, :me) RETURNING *""", **values)
    audit.record(conn, "board.subscribed", "board_subscription", after["id"], before=held, after=after)
    return present(after)


def _own(conn, actor: Actor, subscription_id: str, deleted: bool = False) -> dict:
    held = lifecycle.fetch(conn, "board_subscription", subscription_id, include_deleted=deleted)
    if held is None or held["created_by"] != actor.id:
        raise DataError("not_found", "No such subscription.")
    return held


def unsubscribe(conn, actor: Actor, subscription_id: str, version: int) -> dict:
    _own(conn, actor, subscription_id)
    return lifecycle.soft_delete(conn, "board_subscription", subscription_id, version, present)


def resubscribe(conn, actor: Actor, subscription_id: str) -> dict:
    held = _own(conn, actor, subscription_id, deleted=True)
    if held["deleted_at"] and row(conn, """SELECT id FROM di.boards_subscriptions WHERE created_by=:me AND kind=:k
            AND COALESCE(board_id,'')=COALESCE(:b,'') AND deleted_at IS NULL""",
                                  me=actor.id, k=held["kind"], b=held["board_id"]):
        raise DataError("invalid", "You have already subscribed again.")
    lifecycle.restore(conn, "board_subscription", subscription_id)
    return present(row(conn, "UPDATE di.boards_subscriptions SET next_at=:n WHERE id=:id RETURNING *",
                       id=subscription_id,
                       n=next_at(held["cadence"], held["hour"], held["weekday"], datetime.now(UTC))))


# -- what is said ---------------------------------------------------------------------------------------
def directions(actor: Actor, widget_ids: list[str], most: int = MOST_SAID) -> list[str]:
    """"Free cash down", for the figure tiles among these that the person sees. Never an amount."""
    known, out, seen = tiles.definitions(widget_ids), [], set()
    for id_ in widget_ids:
        w = known.get(id_)
        if w is None or w["type"] != "kpi" or outbox.has_figure(w["title"]) or w["title"] in seen:
            continue
        try:
            change = figures.widget_data(actor, id_)["figure"].get("change")
        except DataError:
            continue        # closed to them, or unreadable: it is simply not said
        seen.add(w["title"])
        if change is None:
            continue
        out.append(f"{w['title']} {'up' if change > 0 else 'down' if change < 0 else 'unchanged'}")
        if len(out) == most:
            break
    return out


def words_for(lead: str, said: list[str], end: str) -> str:
    while True:
        middle = f" {', '.join(said)}." if said else ""
        words = f"{lead}{middle} {end}"
        if len(words) <= TEXT or not said:
            return words[:TEXT]
        said = said[:-1]


def compose(actor: Actor, subscription: dict) -> tuple[str, str] | None:
    """(words, link) for one sending, read as the person; None when the board is no longer theirs to open."""
    if subscription["kind"] == "board":
        try:
            board = service.board(actor, subscription["board_id"])
        except DataError:
            return None
        ids = [t["widget"] for p in board["pages"] for t in p["widgets"]]
        return (words_for(f"“{board['title']}”:", directions(actor, ids), "Open the board for the figures."),
                f"/data/boards/{board['id']}")
    followed = [b for b in service.boards(actor) if b["following"]]
    ids = [t["widget"] for b in followed for p in b["pages"] for t in p["widgets"]]
    said = directions(actor, ids)
    return (words_for("Your weekly brief:", said, "Open your boards for the figures.") if followed else
            "Your weekly brief is empty. Follow a board to have it here.", "/data/boards")


# -- sending ----------------------------------------------------------------------------------------------
def queue_due() -> int:
    """On the clock: one job for each subscription that is due, queued as its person. The key is the sending's own time,
    so a second look queues nothing more."""
    with engine().connect() as conn:
        due = rows(conn, """SELECT * FROM di.boards_subscriptions WHERE deleted_at IS NULL AND status='on'
                            AND next_at <= now() ORDER BY next_at LIMIT :n""", n=MOST_DUE)
    for s in due:
        with acting_as(actor_for_person(s["created_by"])):
            job = submit(KIND, {"subscription": s["id"], "due": s["next_at"].isoformat()},
                         f"board-send:{s['id']}:{s['next_at'].isoformat()}")
        if job["status"] == "failed":       # this sending is lost; the next one is not
            with engine().begin() as conn:
                conn.execute(text("UPDATE di.boards_subscriptions SET next_at=:n WHERE id=:id AND next_at=:was"),
                             {"id": s["id"], "was": s["next_at"],
                              "n": next_at(s["cadence"], s["hour"], s["weekday"], datetime.now(UTC))})
    return len(due)


def run(payload, pub, job, model, emit) -> dict:
    actor = current_actor()
    with engine().connect() as conn:
        s = row(conn, "SELECT * FROM di.boards_subscriptions WHERE id=:id AND created_by=:me AND deleted_at IS NULL",
                id=payload["subscription"], me=actor.id)
    if s is None:
        return {"status": "succeeded", "sent": False}
    said = compose(actor, s) if actor.has("boards") else None
    if said is None and not places.brain_answers():
        return {"status": "succeeded", "sent": False, "later": True}    # who they are is not known now; ask again
    return {"status": "succeeded", "sent": said is not None, **({"words": said[0], "link": said[1]} if said else {})}


def persist(conn, job, result) -> dict:
    """With the job's completion: the event, under an id of its own for this sending, and when the next one is."""
    actor, payload = current_actor(), job["payload"]
    s = row(conn, """SELECT * FROM di.boards_subscriptions WHERE id=:id AND created_by=:me AND deleted_at IS NULL
                     AND next_at=:due FOR UPDATE""", id=payload["subscription"], me=actor.id,
            due=datetime.fromisoformat(payload["due"]))
    if s is None:               # changed, ended or already sent since it was queued
        return {"status": "succeeded", "sent": False}
    if result.get("later"):
        conn.execute(text("UPDATE di.boards_subscriptions SET next_at=:n WHERE id=:id"),
                     {"id": s["id"], "n": datetime.now(UTC) + timedelta(hours=1)})
        return {"status": "succeeded", "sent": False}
    if not result.get("sent"):
        conn.execute(text("""UPDATE di.boards_subscriptions SET status='stopped', stopped_reason=:r, updated_at=now()
                             WHERE id=:id"""), {"id": s["id"], "r": "You can no longer open this board."})
        audit.record(conn, "board.subscription_stopped", "board_subscription", s["id"], before={"status": "on"},
                     after={"status": "stopped"})
        return {"status": "succeeded", "sent": False}
    outbox.emit(conn, "board.summary" if s["kind"] == "board" else "brief.weekly", [actor.id],
                "board" if s["board_id"] else "board_subscription", s["board_id"] or s["id"], result["words"],
                link=result["link"], channels=s["channels"], bundle=False,
                id_=f"evt_{s['id']}_{s['next_at']:%Y%m%d%H}")
    conn.execute(text("UPDATE di.boards_subscriptions SET last_at=now(), next_at=:n, updated_at=now() WHERE id=:id"),
                 {"id": s["id"], "n": next_at(s["cadence"], s["hour"], s["weekday"], datetime.now(UTC))})
    return {"status": "succeeded", "sent": True}


register_job(KIND, run, persist)
register("boards.sending", queue_due)
register("boards.certification", service.sweep_certification, every=600)
