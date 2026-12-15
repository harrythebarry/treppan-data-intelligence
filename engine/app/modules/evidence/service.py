"""Evidence Intelligence, for its routes and for other modules (harness/memory/evidence-api.md). Importing this plugs
its hooks in: cases around a figure, Home's card and what needs a person, and the clock."""

from __future__ import annotations

import json
import logging
from collections.abc import Mapping

from sqlalchemy import text

from app.db import all_rows
from app.errors import ServiceError
from app.modules.figures import service as figures
from app.modules.home import service as home
from app.modules.tasks import service as tasks
from app.platform import audit
from app.platform.actor import Actor, scope_from_setting
from app.platform.errors import DataError
from app.platform.outbox import without_figures
from app.platform.schedule import register

from . import board, cases, claims, descriptions, meetings, packs, pages, playbooks

logger = logging.getLogger(__name__)
case, listed, decide = cases.case, cases.listed, cases.decide


# -- claims and cases ------------------------------------------------------------------------------------
def claim(conn, actor: Actor, body: Mapping) -> dict:
    return cases.case_in(conn, actor, claims.open_claim(conn, actor, body))


def rerun(conn, actor: Actor, case_id: str) -> dict:
    """Check an undecided case again, after new evidence or on a newer load."""
    row = cases.fetch(actor, case_id, conn, lock=True)
    if actor.id not in (row["reviewer"], row["claimant"], row["owner"]):
        raise DataError("forbidden", "Only its reviewer, the task’s owner or who asked for the check runs it again.")
    cases.ensure_open(row)
    if row["state"] == "checking":
        raise DataError("invalid", "It is still being checked.")
    if row["kind"] == "claim":
        if actor.id != row["claimant"]:
            raise DataError("forbidden", "Only who started a claim check runs it again.")
        claims.rerun(conn, actor, row)
        audit.record(conn, "case.rerun", "case", case_id)
    else:
        cases.open_task(conn, actor, board.refresh(conn, board.find(row["task_id"], conn)))
    return cases.case_in(conn, actor, case_id)


def check_task(conn, actor: Actor, ref: str) -> dict:
    """"Check it now", right after marking the task done in Brain."""
    t = pages.fetch(actor, ref)
    last = cases.last_on(t["id"], conn)
    if not pages.may_check(actor, t, last):
        raise DataError("forbidden", "Only the task’s owner, its raiser or its reviewer asks for a check.")
    t = board.refresh(conn, t)
    if t["status"] != "done":
        raise DataError("invalid", "The task is not marked done in Brain yet. Mark it done there, then check it here.")
    if last and last["decision"] and last["decision"]["what"] in cases.FINAL:
        raise DataError("is_record", "Its evidence was accepted, and the case is kept as the record.")
    case_id = cases.open_task(conn, actor, t)
    conn.execute(text("UPDATE di.evidence_tasks SET handled=true, followed=:p WHERE task_id=:t"),
                 {"t": t["id"], "p": figures.active_load()["id"]})
    return {"task": t["id"], "case": case_id}


def ask_override(conn, actor: Actor, ref: str, reason: str) -> dict:
    """Somebody on the task asks its reviewer to accept it against the evidence. It waits for the reviewer."""
    t = pages.fetch(actor, ref)
    if not reason:
        raise DataError("needs_reason", "Give a reason: the reviewer reads it.")
    last = cases.last_on(t["id"], conn)
    if last is None or last["decision"]:
        raise DataError("invalid", "There is no open case to accept.")
    if actor.id == last["reviewer"]:
        cases.decide(conn, actor, last["id"], "override", reason)
        return {"task": t["id"], "case": last["id"]}
    if actor.id not in (t["owner"], t["raiser"]):
        raise DataError("forbidden", "Only the task’s owner or raiser asks for this.")
    if last["override_request"]:
        raise DataError("invalid", "Already asked. The reviewer decides.")
    conn.execute(text("""UPDATE di.evidence_cases SET override_request=CAST(:r AS jsonb) || jsonb_build_object('at', now()),
                            version=version+1, updated_at=now() WHERE id=:id"""),
                 {"id": last["id"], "r": json.dumps({"by": actor.id, "reason": reason}, ensure_ascii=False)})
    audit.record(conn, "case.override_asked", "case", last["id"], reason=without_figures(reason) or None)
    cases.news(conn, last["reviewer"], f"case.asked:{last['id']}", last["id"],
               f"You are asked to accept this anyway: {without_figures(t['title'])}", f"/data/evidence/{last['id']}", severity=1)
    return {"task": t["id"], "case": last["id"]}


# -- descriptions ---------------------------------------------------------------------------------------------
def description(actor: Actor, ref: str) -> dict:
    t = pages.fetch(actor, ref)
    if d := descriptions.current(t):
        return descriptions.present(d)
    raise DataError("not_found", "The task has no description.")


def described(actor: Actor, ref: str) -> dict:
    """The task, for somebody about to write on it: its own people, or not_found."""
    return pages.fetch(actor, ref)


def draft(actor: Actor, ref: str, source: str) -> dict:
    t = pages.fetch(actor, ref)
    descriptions.ensure_writer(actor, t)
    return {"task": t["id"], **descriptions.draft(t, source)}


# -- around a figure, and Home -----------------------------------------------------------------------------------
def around(actor: Actor, kpi: str, slice_: str) -> tuple[list[dict], int]:
    """The cases on a figure: those this person may open, and how many more there are on rows that are open to them. One
    on the group's figure is not mentioned to somebody who sees one company of it."""
    items, hidden = [], 0
    for row in packs.on_figure(actor, kpi, slice_):
        try:
            shown = cases.present(actor, cases.fetch(actor, row["id"]), full=False)
            items.append({"kind": "case", "id": row["id"], "title": shown["subject"]})
        except DataError:
            hidden += figures.sees_rows(actor, kpi, slice_, scope_from_setting(row["computed_scope"]))
    return items, hidden


TO_REVIEW = """SELECT c.id, c.name, c.created_at, c.verdict FROM di.evidence_cases c WHERE c.reviewer=:me AND c.decision IS NULL
               AND c.kind='task_done' AND c.state='checked' AND c.deleted_at IS NULL ORDER BY c.created_at"""


def waiting(actor: Actor) -> dict:
    rows = all_rows(TO_REVIEW, {"me": actor.id})
    if not rows:
        return {}
    return {"count": len(rows), "label": f"{len(rows)} to review", "headline": without_figures(rows[-1]["name"])}


def needs(actor: Actor) -> list[dict]:
    out = [{"id": f"case-{r['id']}", "module": "evidence", "title": f"Review: {without_figures(r['name'])}",
            "detail": cases.WORDS[r["verdict"]], "due": r["created_at"].date().isoformat(), "urgent": r["verdict"] == "contradicted",
            "to": f"/data/evidence/{r['id']}"} for r in all_rows(TO_REVIEW, {"me": actor.id})]
    for r in all_rows("""SELECT DISTINCT ON (c.task_id) c.task_id, c.name, c.decision FROM di.evidence_cases c
                         JOIN di.evidence_tasks t ON t.task_id=c.task_id WHERE t.owner=:me AND t.status='done'
                         AND c.kind='task_done' AND c.deleted_at IS NULL ORDER BY c.task_id, c.created_at DESC""",
                      {"me": actor.id}):
        what = (r["decision"] or {}).get("what")
        if what in ("more", "correct", "reopen"):
            out.append({"id": f"asked-{r['task_id']}", "module": "evidence", "title": without_figures(r["name"]),
                        "detail": cases.TOLD[what], "due": r["decision"]["at"][:10], "urgent": True,
                        "to": f"/data/evidence/tasks/{r['task_id']}"})
    return out


def keep_up() -> None:
    """On the clock: cases for tasks marked done, newer loads, and jobs that failed or never started."""
    for part in (cases.follow, claims.settle, packs.settle):
        try:
            part()
        except (DataError, ServiceError) as error:
            logger.warning("evidence_not_kept_up %s %s", part.__module__, getattr(error, "code", ""))


tasks.register_settled(pages.settled)
figures.register_around("evidence", around)
home.register_module("evidence", waiting)
home.register_needs("evidence", needs)
register("evidence.cases", keep_up, every=60)
__all__ = ["around", "ask_override", "case", "check_task", "claim", "decide", "described", "description", "draft", "keep_up",
           "listed", "meetings", "needs", "packs", "pages", "playbooks", "rerun", "waiting"]
