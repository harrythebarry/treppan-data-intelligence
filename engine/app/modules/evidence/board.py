"""Brain's tasks as Evidence sees them, from any source: one tied to a figure (the tasks module holds its link), or any
other task somebody described ("How we will know it is done"). Brain holds the task; this is its last reading."""

from __future__ import annotations

import json
import logging
from collections.abc import Mapping

from sqlalchemy import text

from app.brain import BrainError, BrainUnavailable, Task, brain
from app.db import all_rows, one
from app.modules.tasks import service as tasks
from app.modules.tasks import verify
from app.platform.actor import Actor
from app.platform.errors import DataError

logger = logging.getLogger(__name__)


def from_link(link: Mapping) -> dict:
    return {"id": link["task_id"], "title": link["title"], "project_id": link["project_id"], "place": link["place"],
            "url": link["task_url"], "owner": link["owner"], "raiser": link["raiser"], "watchers": link["watchers"] or [],
            "due": link["due"], "status": link["brain_status"], "since": link["created_at"], "link": dict(link)}


def from_row(row: Mapping) -> dict:
    return {"id": row["task_id"], **{k: row[k] for k in ("title", "project_id", "place", "url", "owner", "raiser",
                                                        "watchers", "due", "status", "since")}, "link": None}


def asked(ids: list[str]) -> list[Task]:
    """From Brain now. Its being away is said plainly: without it nobody can say whose task this is."""
    try:
        return [t for t in brain().tasks(ids=ids) if not t.deleted]
    except (BrainError, BrainUnavailable) as error:
        raise DataError("data_unavailable", "Brain did not answer. Try again in a moment.") from error


def place_of(task: Task) -> str:
    try:
        project = next((p for p in brain().org().projects if p.id == task.project_id), None)
    except (BrainError, BrainUnavailable):
        return ""
    if project is None:
        return ""
    area = next((a.name for a in project.work_areas if a.id == task.work_area_id), None)
    return project.name + (f" › {area}" if area else "")


def from_brain(task: Task) -> dict:
    return {"id": task.id, "title": task.title, "project_id": task.project_id, "place": place_of(task), "url": task.url,
            "owner": task.owner_id, "raiser": task.raiser_id, "watchers": list(task.watchers), "due": task.due_date,
            "status": task.status, "since": task.created_at, "link": None}


def find(task_id: str, conn=None) -> dict:
    """The task, or not_found. Nothing is checked about who asks: see `visible`."""
    if link := tasks.link_of(task_id, conn):
        return from_link(link)
    row = one("SELECT * FROM di.evidence_tasks WHERE task_id=:t", {"t": task_id}, conn)
    if row and not row["linked"]:
        return from_row(row)
    found = next(iter(asked([task_id])), None)
    if found is None:
        raise DataError("not_found", "No such task.")
    return from_brain(found)


def remember(conn, t: Mapping) -> None:
    """Keep a task among those the clock follows."""
    conn.execute(text("""INSERT INTO di.evidence_tasks(task_id,title,project_id,place,url,owner,raiser,watchers,due,status,
                            linked,since) VALUES(:id,:title,:p,:place,:url,:o,:r,CAST(:w AS jsonb),:due,:s,:l,:since)
                         ON CONFLICT (task_id) DO UPDATE SET title=EXCLUDED.title, project_id=EXCLUDED.project_id,
                            place=CASE WHEN EXCLUDED.place='' THEN di.evidence_tasks.place ELSE EXCLUDED.place END,
                            url=EXCLUDED.url, owner=EXCLUDED.owner, raiser=EXCLUDED.raiser, watchers=EXCLUDED.watchers,
                            due=EXCLUDED.due, status=EXCLUDED.status, linked=EXCLUDED.linked, synced_at=now()"""),
                 {"id": t["id"], "title": t["title"], "p": t["project_id"], "place": t["place"], "url": t["url"],
                  "o": t["owner"], "r": t["raiser"], "w": json.dumps(list(t["watchers"])), "due": t["due"],
                  "s": t["status"], "l": t["link"] is not None, "since": t["since"]})


def refresh(conn, t: dict) -> dict:
    """The task as Brain has it this moment, for somebody who says "check it now" right after marking it done."""
    found = next(iter(asked([t["id"]])), None)
    if found is None:
        raise DataError("not_found", "The task is no longer in Brain.")
    if t["link"]:
        verify.mirror(conn, found)
        return find(t["id"], conn)
    fresh = {**from_brain(found), "place": t["place"]}
    remember(conn, fresh)
    return fresh


def sync(conn_factory) -> int:
    """Read Brain's side of the described tasks that the tasks module does not follow."""
    rows = all_rows("SELECT * FROM di.evidence_tasks WHERE NOT linked AND status<>'cancelled'")
    if not rows:
        return 0
    found = {t.id: t for t in brain().tasks(ids=[r["task_id"] for r in rows])}
    with conn_factory() as conn:
        for row in rows:
            task = found.get(row["task_id"])
            if task is None or task.deleted:
                conn.execute(text("UPDATE di.evidence_tasks SET status='cancelled', synced_at=now() WHERE task_id=:t"),
                             {"t": row["task_id"]})
            else:
                remember(conn, {**from_row(row), "title": task.title, "url": task.url, "owner": task.owner_id,
                                "raiser": task.raiser_id, "watchers": list(task.watchers), "due": task.due_date,
                                "status": task.status})
    return len(rows)


# -- who ---------------------------------------------------------------------------------------------
def involved(actor: Actor, t: Mapping) -> bool:
    return actor.id in (t["owner"], t["raiser"], *t["watchers"])


def visible(actor: Actor, t: Mapping, also: tuple[str | None, ...] = ()) -> bool:
    """Its own people, those named on it (`also`: who reviews it, who can confirm it), and, with Evidence, whoever is
    really open to the figure it is tied to (seeing that figure through a task of their own opens no other task) or, of a
    task tied to none, holds a role at the group. A state says whether a figure reached its target, so a role at the
    group without the figure's domain does not open it."""
    if involved(actor, t) or actor.id in also:
        return True
    if not actor.has("evidence"):
        return False
    return tasks.open_to(actor, t["link"]) if t["link"] else actor.scope == "*"


def reviewer_of(t: Mapping) -> str:
    """Who raised it; else, or when that is its owner, the lead of its project. Nobody reviews their own work while
    somebody else can."""
    if t["raiser"] and t["raiser"] != t["owner"]:
        return t["raiser"]
    try:
        lead = next((p.lead_id for p in brain().org().projects if p.id == t["project_id"]), None)
    except (BrainError, BrainUnavailable):
        lead = None
    return lead if lead and lead != t["owner"] else t["raiser"] or t["owner"] or ""
