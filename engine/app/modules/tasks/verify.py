"""What each load says about the tracked tasks, and telling Brain (integration plan section 9).

A fact is sent, never a verdict of ours on the work: `target_met`, `not_met` or `under_review`. Brain combines it with
whether the owner marked the task done. "The figure moved" on a task still being worked on is said only once two loads
agree. On a finished task one load is enough: Brain shows verified, or awaiting the figure, and a verified task falls
back only when two loads agree. Facts wait in di.tasks_facts until Brain has taken them; each has a stable id, so one
sent twice changes nothing."""

from __future__ import annotations

import logging
from collections.abc import Mapping

from sqlalchemy import text

from app.brain import BrainError, BrainNotFound, BrainUnavailable, Fact, Task, brain
from app.db import all_rows, engine

from . import reading

logger = logging.getLogger(__name__)
SWEEP_AFTER_MINUTES = 10
LIVE = "status='linked' AND deleted_at IS NULL AND brain_status<>'cancelled'"


# -- on a load --------------------------------------------------------------------------------
def read_all(pub) -> dict[str, tuple[float | None, str]]:
    """{link id: (its figure on this load, met | not_met | under_review)} for the tasks raised on an earlier load."""
    out = {}
    for link in all_rows(f"SELECT * FROM di.tasks_links WHERE {LIVE} AND raised_as_of<:a ORDER BY id", {"a": pub["as_of"]}):
        try:
            value = reading.read(pub, link["kpi"], link["request"])
            out[str(link["id"])] = (value, reading.verdict(pub, link["kpi"], link["op"], link["target"], value))
        except Exception as error:  # noqa: BLE001 - a figure that cannot be read is no verdict
            logger.warning("task_not_verified", extra={"link": str(link["id"]), "error_type": type(error).__name__})
    return out


def write_all(conn, pub, checks: Mapping[str, tuple[float | None, str]]) -> None:
    for link_id, (value, verdict) in checks.items():
        conn.execute(text("""INSERT INTO di.tasks_checks(link_id,publication_id,as_of,value,verdict) VALUES(:l,:p,:a,:v,:k)
                             ON CONFLICT DO NOTHING"""),
                     {"l": link_id, "p": pub["id"], "a": pub["as_of"], "v": value, "k": verdict})
        conclude(conn, link_id)


def fact_for(done: bool, verdicts: list[str], last: str | None) -> str | None:
    """What to tell Brain, from the verdicts (newest first) and the last fact's kind."""
    now, before = verdicts[0], verdicts[1] if len(verdicts) > 1 else None
    if now == "under_review":
        return "under_review"
    if now == "met":
        return "target_met" if done or before == "met" else None
    if last == "target_met":
        return "not_met" if before == "not_met" else None       # one bad load does not undo it
    return "not_met" if done or last == "under_review" else None


def conclude(conn, link_id) -> str | None:
    """Work out the fact the link's checks and status give now, and queue it unless Brain was already told."""
    link = conn.execute(text("SELECT * FROM di.tasks_links WHERE id=:id FOR UPDATE"), {"id": link_id}).mappings().first()
    checks = conn.execute(text("""SELECT * FROM di.tasks_checks WHERE link_id=:l ORDER BY as_of DESC, at DESC LIMIT 2"""),
                          {"l": link_id}).mappings().all()
    if not link or not checks or link["status"] != "linked":
        return None
    done = link["brain_status"] == "done"
    last = conn.execute(text("SELECT fact_id, kind FROM di.tasks_facts WHERE link_id=:l ORDER BY seq DESC LIMIT 1"),
                        {"l": link_id}).mappings().first()
    kind = fact_for(done, [c["verdict"] for c in checks], last["kind"] if last else None)
    work = "done" if done else "open"
    if kind is None or (last and last["kind"] == kind and last["fact_id"].endswith(f":{work}")):
        return None
    load = checks[0]["publication_id"]
    return conn.execute(text("""INSERT INTO di.tasks_facts(fact_id,link_id,publication_id,kind) VALUES(:f,:l,:p,:k)
                                ON CONFLICT DO NOTHING RETURNING fact_id"""),
                        {"f": f"fact:{link_id}:{load}:{kind}:{work}", "l": link_id, "p": load, "k": kind}).scalar()


# -- with Brain -------------------------------------------------------------------------------
def mirror(conn, task: Task) -> None:
    """Keep what Brain says of a task: its people, its status, whether it is gone. Nothing here is decided by us."""
    import json

    row = conn.execute(text("""UPDATE di.tasks_links SET brain_status=:s, brain_state=:d, owner=COALESCE(:o,owner),
                                  watchers=CAST(:w AS jsonb), due=COALESCE(:due,due), title=:t, task_url=:u, synced_at=now(),
                                  deleted_at=CASE WHEN :gone THEN COALESCE(deleted_at,now()) ELSE deleted_at END,
                                  deleted_by=CASE WHEN :gone THEN COALESCE(deleted_by,'system:verify') ELSE deleted_by END
                               WHERE task_id=:id RETURNING id, brain_status"""),
                       {"s": task.status, "d": task.data_state, "o": task.owner_id, "w": json.dumps(list(task.watchers)),
                        "due": task.due_date, "t": task.title, "u": task.url, "gone": task.deleted, "id": task.id}
                       ).mappings().first()
    if row:
        conclude(conn, row["id"])      # done since the last load: the figure may already be there


def sync() -> int:
    ids = [r["task_id"] for r in all_rows(f"SELECT task_id FROM di.tasks_links WHERE {LIVE} ORDER BY synced_at NULLS FIRST")]
    if not ids:
        return 0
    tasks = brain().tasks(ids=ids)
    with engine().begin() as conn:
        for task in tasks:
            mirror(conn, task)
    return len(tasks)


def sweep() -> int:
    """A link whose task was never confirmed: Brain says whether it exists. If it does, the link is completed; if not,
    it is removed. The link is always written first, so a task can never exist without one."""
    from .service import confirm

    rows = all_rows("""SELECT id FROM di.tasks_links WHERE status='pending'
                       AND updated_at < now() - make_interval(mins => :m)""", {"m": SWEEP_AFTER_MINUTES})
    if not rows:
        return 0
    ids = [str(r["id"]) for r in rows]
    found = {t.link_id: t for t in brain().tasks(link_ids=ids)}
    with engine().begin() as conn:
        for link_id in ids:
            if task := found.get(link_id):
                confirm(conn, link_id, task)
            else:
                conn.execute(text("DELETE FROM di.tasks_links WHERE id=:id AND status='pending'"), {"id": link_id})
    return len(ids)


def send() -> int:
    """Send what Brain has not taken yet, in order."""
    sent = 0
    for f in all_rows("""SELECT f.*, l.task_id FROM di.tasks_facts f JOIN di.tasks_links l ON l.id=f.link_id
                         WHERE f.sent_at IS NULL AND l.task_id IS NOT NULL ORDER BY f.seq LIMIT 200"""):
        try:
            state = brain().add_fact(f["task_id"], Fact(f["fact_id"], f["kind"], str(f["publication_id"]), f["at"])).data_state
        except BrainNotFound:
            state = None               # the task is gone; the next sync says so
        with engine().begin() as conn:
            conn.execute(text("UPDATE di.tasks_facts SET sent_at=now() WHERE fact_id=:f"), {"f": f["fact_id"]})
            conn.execute(text("UPDATE di.tasks_links SET brain_state=:s WHERE id=:l"), {"s": state, "l": f["link_id"]})
        sent += 1
    return sent


def keep_up() -> dict:
    """The worker's clock: settle unconfirmed links, read Brain's side of each task, send the facts. Brain being away
    is not an error here: what is left waits for the next minute."""
    out = {}
    for name, work in (("swept", sweep), ("synced", sync), ("sent", send)):
        try:
            out[name] = work()
        except BrainUnavailable:
            return out
        except BrainError as error:
            logger.warning("brain_refused %s %s", name, error.code)
    return out
