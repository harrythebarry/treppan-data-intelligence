"""Cases: opened when a task is marked done or a claim is checked, reviewed by one person, and kept once decided.

Reading is always as the reader. A figure shows only where the reader's access covers every row and domain it was read
with. A record of Brain shows only when Brain opens it to the reader now; the others are counted."""

from __future__ import annotations

import json
import logging
from collections.abc import Iterable, Mapping

from sqlalchemy import text

from app import db
from app.brain import BrainError, BrainUnavailable
from app.db import all_rows, engine, one
from app.modules.figures import service as figures
from app.modules.figures.domains import domains_of_measures, tracked_opens
from app.modules.lens.attention import Item, register_still, tell
from app.platform import audit, lifecycle, results
from app.platform.actor import Actor, scope_from_setting
from app.platform.errors import DataError
from app.platform.outbox import has_figure, without_figures

from . import board, context, descriptions
from .checking import check_task, name_of
from .verdicts import WORDS, names_another

logger = logging.getLogger(__name__)
# A case made from something said in a room or a meeting is there only for whoever may read that (`readable`). The table
# refuses an empty source, so this and `row["source"]` always agree.
lifecycle.register("claim", "di.evidence_cases", is_record="decision IS NOT NULL", name_column="name",
                   is_private="source IS NOT NULL")

JOINED = """SELECT c.*, k.statement, k.summary, k.checks, k.artifacts, k.refs, k.query, k.plan, k.explanation,
                   k.computed_scope, k.computed_reads, t.owner, t.raiser, t.watchers, t.status AS task_status
            FROM di.evidence_cases c JOIN di.evidence_checks k ON k.case_id=c.id
            LEFT JOIN di.evidence_tasks t ON t.task_id=c.task_id"""
MINE = """(c.reviewer=:me OR c.claimant=:me OR (:evidence AND (:whole OR t.owner=:me OR t.raiser=:me OR t.watchers ? :me)))"""
CLOSED_CHECK = "A check of a figure outside your data access"
CLOSED_SUMMARY = "Checked against a figure outside your data access: the verdict is shown without its figures."
CLOSED_REASON = "The reason states a figure outside your data access."
CLOSED_EXPORT = "Outside your export access"
KIND = {"mail": "mail", "document": "document", "meeting": "meeting", "whatsapp": "whatsapp"}
SOURCE = {"mail": "Mail", "document": "Documents", "meeting": "Meetings", "whatsapp": "WhatsApp"}
FINAL = ("accept", "override")


# -- reading ------------------------------------------------------------------------------------
def whose(actor: Actor) -> dict:
    return {"me": actor.id, "evidence": actor.has("evidence"), "whole": actor.scope == "*"}


def readable(actor: Actor, rows: Iterable[Mapping]) -> list[Mapping]:
    """Of these cases, those this person may read. Every path that shows, lists, counts or packs a case passes here.

    A claim made from something said in a meeting or a room is as private as what was said: it is there for who started
    it, and for whoever may open that message or statement now. Seeing its figure is not enough, and for everybody else
    there is no such case. When the place cannot be asked, only who started it reads it. The answer is never kept.

    A case of a finished task is there for whoever the task is there for (board.visible): its people, its reviewer, and
    whoever its figure is open to."""
    rows = [r for r in rows if r["kind"] != "task_done" or not r["kpi"] or _of_open_task(actor, r)]
    others = [r["source"] for r in rows if r["source"] and r["claimant"] != actor.id]
    opens = sources_open(actor, others) if others else set()
    return [r for r in rows if not r["source"] or r["claimant"] == actor.id or key_of(r["source"]) in opens]


def _of_open_task(actor: Actor, row: Mapping) -> bool:
    return actor.id in (row["reviewer"], row["owner"], row["raiser"], *(row["watchers"] or [])) or figures.sees_rows(
        actor, row["kpi"], row["slice"], scope_from_setting(row["computed_scope"]), refs=[])


def _still(actor: Actor, told: list[Mapping]) -> list[Mapping]:
    """The people of a case hear of it: who reviews it, who made the claim, and those of its task."""
    rows = all_rows(f"{JOINED} WHERE c.id = ANY(:ids) AND c.deleted_at IS NULL", {"ids": [r["object_id"] for r in told]})
    open_ = {r["id"] for r in readable(actor, rows)
             if actor.id in (r["reviewer"], r["claimant"], r["owner"], r["raiser"], *(r["watchers"] or []))}
    return [r for r in told if r["object_id"] in open_]


register_still("case", _still)


def key_of(source: Mapping) -> tuple:
    return source.get("meeting"), source.get("statement"), source.get("room"), source.get("message")


def sources_open(actor: Actor, sources: list[Mapping]) -> set[tuple]:
    """Which of these messages and statements this person may read now."""
    from app.modules.rooms import service as rooms

    # Being in the room is not enough: a held message, one taken back or one on figures they do not see gives no words.
    said_in_rooms = {(s["room"], s["message"]) for s in sources if s.get("room")}
    out: set[tuple] = {(None, None, *m) for m in rooms.may_read(actor, said_in_rooms)} if said_in_rooms else set()
    for meeting in {s["meeting"] for s in sources if s.get("meeting")}:
        try:
            out |= {(meeting, s.id, None, None) for s in _meeting(actor, meeting).statements}
        except (BrainError, BrainUnavailable):
            continue
    return out


def fetch(actor: Actor, case_id: str, conn=None, lock: bool = False) -> dict:
    """The case with its check, or not_found: the same for a case that is not there and one this person may not open."""
    row = one(f"{JOINED} WHERE c.id=:id AND c.deleted_at IS NULL AND {MINE}" + (" FOR UPDATE OF c" if lock else ""),
              {"id": case_id, **whose(actor)}, conn)
    if row is None or not readable(actor, [row]):
        raise DataError("not_found", "No such case.")
    return row


def figure_opens(actor: Actor, row: Mapping, minimum: str = "view") -> bool:
    """Whether the reader's access covers what the case's figures were read with. At the level Tracked, the people of a
    task see its one figure, where their own rows cover it; never in a file."""
    if results.row_visible(row, actor, minimum=minimum):
        return True
    if minimum != "view" or not row["task_id"] or not row["kpi"]:
        return False
    tied = actor.id in (row["owner"], row["raiser"], *(row["watchers"] or []))
    return tracked_opens(actor, domains_of_measures([row["kpi"]]), scope_from_setting(row["computed_scope"]), tied)


def statement_of(actor: Actor, row: Mapping, opens: bool) -> str:
    """A claim's words. One held in a meeting or a room is read there, as the reader."""
    source = row["source"] or {}
    if source.get("meeting"):
        words = statement_in(actor, source)
        return f"“{words}”" if words else "A statement from a meeting you cannot open"
    if source.get("room"):
        words = statement_in(actor, source)
        return f"“{words}”" if words else "A statement from a Dataroom"
    words = row["statement"] or ""
    if not opens and has_figure(words):
        return f"“{without_figures(words)}” (its figures are outside your data access)"
    return f"“{words}”"


def statement_in(actor: Actor, source: Mapping) -> str | None:
    try:
        if source.get("meeting"):
            held = _meeting(actor, source["meeting"])
            return next((s.text for s in held.statements if s.id == source["statement"]), None)
        from app.modules.rooms import service as rooms

        return rooms.statement(actor, source["room"], source["message"])["text"]
    except (DataError, BrainError, BrainUnavailable, ImportError, KeyError):
        return None


def _meeting(actor: Actor, meeting_id: str):
    from app.brain import brain

    return brain().meeting_statements(actor.id, meeting_id)


def said(words: str | None, opens: bool) -> str | None:
    """A reason somebody wrote: it may state the figure."""
    return CLOSED_REASON if words and not opens and has_figure(words) else words


def present(actor: Actor, row: Mapping, *, full: bool = True, minimum: str = "view") -> dict:
    """The case as this person may read it. Without `full` (the list) Brain is not asked, and `brief` says so."""
    opens = figure_opens(actor, row, minimum)
    closed = CLOSED_CHECK if minimum == "view" else CLOSED_EXPORT
    claim = row["kind"] == "claim"
    out = {"id": row["id"], "kind": row["kind"], "verdict": row["verdict"], "reviewer": row["reviewer"],
           "subject": statement_of(actor, row, opens) if claim else row["name"],
           "summary": CLOSED_SUMMARY if claim and row["checks"] and not opens else row["summary"], "where": row["said_where"],
           "checked": row["checked_at"], "assertions": [], "artifacts": [], "hiddenCount": 0, "state": row["state"],
           **lifecycle.lifecycle_of(row)}
    who = row["said_where"] if claim else name_of(row["owner"])
    out["meta"] = f"{who} · {row['created_at']:%-d %b}" if who else f"{row['created_at']:%-d %b}"
    for key in ("claimant", "kpi", "slice"):
        if row[key]:
            out[key] = row[key]
    if row["task_id"]:
        out["task"] = row["task_id"]
        out["owner"] = row["owner"]
        if row["task_status"] not in (None, "done") and not row["decision"]:
            out["note"] = "The task is open again on its board."
    if row["publication_id"]:
        out["load"] = figures.present_load(db.publication(row["publication_id"]))
    if row["decision"]:
        out["decision"] = {**row["decision"], "reason": said(row["decision"].get("reason"), opens)}
        if not out["decision"]["reason"]:
            out["decision"].pop("reason")
    if row["override_request"]:
        out["overrideRequest"] = {**row["override_request"], "reason": said(row["override_request"]["reason"], opens)}
    for c in row["checks"]:
        shown = opens or not c["figure"]
        out["assertions"].append({"verdict": c["verdict"], "text": c["text"] if shown else closed,
                                  **({} if shown else {"closed": True})})
    if not full:
        return {**out, "brief": True}
    if row["explanation"] and opens:
        out["explanation"] = row["explanation"]
    for a in row["artifacts"]:
        if opens or not a.get("figure"):
            out["artifacts"].append({k: a[k] for k in ("kind", "title", "where", "side")})
        else:
            out["hiddenCount"] += 1
    found = context.read_as(actor, row["query"], row["refs"])
    for i in found.items:
        when = f" · {i.at:%-d %b %Y}" if i.at else ""
        out["artifacts"].append({"kind": KIND[i.kind], "title": i.title, "where": f"{SOURCE[i.kind]}{when}", "side": "for",
                                 "link": i.link, "matched": True})
    out["hiddenCount"] += found.hidden
    if not found.read:
        out["recordsUnread"] = True
    return out


def case(actor: Actor, case_id: str) -> dict:
    return present(actor, fetch(actor, case_id))


def listed(actor: Actor, queue: str, after: list | None, limit: int) -> list[dict]:
    """The newest `limit` cases after this one that this person may read. It looks further for each it leaves out, so
    that a short page never says that something was."""
    out: list[dict] = []
    while len(out) < limit:
        rows = page_of(actor, queue, after, limit)
        out += readable(actor, rows)
        if len(rows) < limit:
            break
        after = [rows[-1]["created_at"], rows[-1]["id"]]
    return out[:limit]


def page_of(actor: Actor, queue: str, after: list | None, limit: int) -> list[dict]:
    where = "c.deleted_at IS NULL" + ("" if queue == "all" else " AND c.decision IS NULL")
    params = {**whose(actor), "limit": limit}
    if after:
        where += " AND (c.created_at,c.id)<(CAST(:at AS timestamptz),:id)"
        params |= {"at": after[0], "id": after[1]}
    return all_rows(f"{JOINED} WHERE {where} AND {MINE} ORDER BY c.created_at DESC, c.id DESC LIMIT :limit", params)


# -- writing --------------------------------------------------------------------------------------
def lock_task(conn, task_id: str) -> None:
    conn.execute(text("SELECT pg_advisory_xact_lock(hashtext(:k))"), {"k": f"evidence-task:{task_id}"})


def last_on(task_id: str, conn=None) -> dict | None:
    """The task's newest case."""
    return one(f"""{JOINED} WHERE c.task_id=:t AND c.kind='task_done' AND c.deleted_at IS NULL
                   ORDER BY (c.decision IS NULL) DESC, c.created_at DESC LIMIT 1""", {"t": task_id}, conn)


def store(conn, case_id: str, result: Mapping, state: str = "checked") -> None:
    """Write what a check found. The verdict is the one the rules gave: an explanation that names another is dropped."""
    explanation = result.get("explanation")
    if explanation and names_another(explanation, result["verdict"]):
        logger.warning("explanation_dropped %s", case_id)
        explanation = None
    conn.execute(text("""UPDATE di.evidence_cases SET verdict=:v, state=:s, publication_id=:p, checked_at=now(),
                            version=version+1, updated_at=now() WHERE id=:id AND decision IS NULL"""),
                 {"id": case_id, "v": result["verdict"], "s": state, "p": result["publication_id"]})
    values = {k: result[k] for k in ("statement", "summary", "computed_scope", "computed_reads")}
    values |= {k: None if result[k] is None else json.dumps(result[k], ensure_ascii=False)
               for k in ("checks", "artifacts", "refs", "query", "plan")}
    conn.execute(text("""INSERT INTO di.evidence_checks(case_id,statement,summary,checks,artifacts,refs,query,plan,explanation,
                            computed_scope,computed_reads)
                         VALUES(:id,:statement,:summary,CAST(:checks AS jsonb),CAST(:artifacts AS jsonb),CAST(:refs AS jsonb),
                            CAST(:query AS jsonb),CAST(:plan AS jsonb),:explanation,:computed_scope,
                            CAST(:computed_reads AS jsonb))
                         ON CONFLICT (case_id) DO UPDATE SET statement=EXCLUDED.statement, summary=EXCLUDED.summary,
                            checks=EXCLUDED.checks, artifacts=EXCLUDED.artifacts, refs=EXCLUDED.refs, query=EXCLUDED.query,
                            plan=EXCLUDED.plan, explanation=EXCLUDED.explanation, computed_scope=EXCLUDED.computed_scope,
                            computed_reads=EXCLUDED.computed_reads"""),
                 {**values, "id": case_id, "explanation": explanation})


def open_task(conn, actor: Actor, t: Mapping) -> str:
    """Check a finished task: its open case is checked again, or a new one opens for its reviewer."""
    lock_task(conn, t["id"])
    board.remember(conn, t)
    descriptions.keep(conn, t)
    last = last_on(t["id"], conn)
    if last and not last["decision"]:
        store(conn, last["id"], check_task(t, last["reviewer"]))
        audit.record(conn, "case.rerun", "case", last["id"])
        return last["id"]
    reviewer = board.reviewer_of(t)
    result = check_task(t, reviewer)
    link = t["link"] or {}
    case_id = conn.execute(text("""INSERT INTO di.evidence_cases(kind,task_id,name,kpi,slice,verdict,reviewer,created_by)
                                   VALUES('task_done',:t,:n,:k,:s,:v,:r,:by) RETURNING id"""),
                           {"t": t["id"], "n": t["title"], "k": link.get("kpi"), "s": link.get("slice"),
                            "v": result["verdict"], "r": reviewer, "by": actor.id}).scalar_one()
    store(conn, case_id, result)
    audit.record(conn, "case.opened", "case", case_id, after={"task": t["id"], "verdict": result["verdict"]})
    title = without_figures(t["title"])
    news(conn, reviewer, f"case.opened:{case_id}", case_id, f"Marked done, for you to review: {title}",
         f"/data/evidence/{case_id}", severity=1)
    if result["verdict"] != "supported" and t["owner"] not in (None, reviewer):
        news(conn, t["owner"], f"case.missing:{case_id}", case_id, f"{WORDS[result['verdict']]}: {title}. See what was "
             "looked for and where", f"/data/evidence/tasks/{t['id']}", severity=2)
    return case_id


def news(conn, person: str, event_id: str, case_id: str, words: str, link: str, severity: int) -> None:
    """Through the one door to a person, so that nobody gets more than five a day."""
    if person:
        tell(conn, person, [Item(event_id=event_id, type=event_id.split(":")[0], object_type="case", object_id=case_id,
                                 text=words[:300], link=link, severity=severity, can_act=True, kind="Evidence")])


# -- deciding ---------------------------------------------------------------------------------------
TOLD = {"accept": "Accepted on the evidence", "wait": "The reviewer waits for the figure",
        "more": "The reviewer asks for more evidence", "correct": "The reviewer asks for a correction",
        "confirm": "The reviewer asks who can confirm it", "reopen": "The reviewer asks you to reopen it",
        "override": "Accepted, with a reason"}


def decide(conn, actor: Actor, case_id: str, what: str, reason: str | None) -> dict:
    """The reviewer's decision. The case becomes a record: it is never checked again, changed or deleted."""
    row = fetch(actor, case_id, conn, lock=True)
    if row["reviewer"] != actor.id:
        raise DataError("forbidden", "Only the case’s reviewer decides it.")
    ensure_open(row)
    if row["state"] == "checking":
        raise DataError("invalid", "It is still being checked. Decide once its verdict is here.")
    if row["kind"] == "claim" and what == "reopen":
        raise DataError("invalid", "A claim has no task to reopen.")
    reason = (reason or "").strip()
    if what in ("override", "reopen") and not reason:
        raise DataError("needs_reason", "Give a reason: it is kept on the case.")
    decision = {"what": what, "by": actor.id, "verdict": row["verdict"], **({"reason": reason} if reason else {})}
    conn.execute(text("""UPDATE di.evidence_cases SET decision=CAST(:d AS jsonb) || jsonb_build_object('at', now()),
                            version=version+1, updated_at=now() WHERE id=:id"""),
                 {"id": case_id, "d": json.dumps(decision, ensure_ascii=False)})
    # The reason may state a figure, and the audit is read by people who see none: it stays whole on the case. Of a claim
    # from a room or a meeting the audit keeps only that it was decided.
    private = bool(row["source"])
    audit.record(conn, "case.overridden" if what == "override" else "case.decided", "case", case_id,
                 before=None if private else {"verdict": row["verdict"]}, after=None if private else {"decision": what},
                 reason=None if private else without_figures(reason) or None)
    if row["task_id"]:
        told(conn, actor, row, what)
    return case_in(conn, actor, case_id)


def told(conn, actor: Actor, row: Mapping, what: str) -> None:
    link, title = f"/data/evidence/tasks/{row['task_id']}", without_figures(row["name"])
    if row["owner"] and row["owner"] != actor.id:
        news(conn, row["owner"], f"case.decided:{row['id']}", row["id"], f"{TOLD[what]}: {title}", link, severity=1)
    if what == "confirm":
        held = one("SELECT confirm FROM di.evidence_descriptions WHERE id=:t AND deleted_at IS NULL", {"t": row["task_id"]},
                   conn)
        if held and held["confirm"] not in (None, actor.id, row["owner"]):
            news(conn, held["confirm"], f"case.confirm:{row['id']}", row["id"], f"Can you confirm this is done? {title}",
                 link, severity=1)


def ensure_open(row: Mapping) -> None:
    if row["decision"]:
        raise DataError("is_record", "This case is decided and kept as the record.")


def case_in(conn, actor: Actor, case_id: str) -> dict:
    return present(actor, fetch(actor, case_id, conn))


# -- the clock ----------------------------------------------------------------------------------------
def copy_links(conn) -> None:
    """The tasks module follows the tasks tied to a figure; keep what it last read beside the others."""
    conn.execute(text("""
        INSERT INTO di.evidence_tasks(task_id,title,project_id,place,url,owner,raiser,watchers,due,status,linked,since)
        SELECT task_id,title,project_id,place,task_url,owner,raiser,watchers,due,brain_status,true,created_at
        FROM di.tasks_links WHERE status='linked' AND deleted_at IS NULL
        ON CONFLICT (task_id) DO UPDATE SET title=EXCLUDED.title, owner=EXCLUDED.owner, raiser=EXCLUDED.raiser,
            watchers=EXCLUDED.watchers, due=EXCLUDED.due, status=EXCLUDED.status, url=EXCLUDED.url, linked=true, synced_at=now()
        WHERE (di.evidence_tasks.title,di.evidence_tasks.owner,di.evidence_tasks.raiser,di.evidence_tasks.watchers,
               di.evidence_tasks.due,di.evidence_tasks.status,di.evidence_tasks.linked)
            IS DISTINCT FROM (EXCLUDED.title,EXCLUDED.owner,EXCLUDED.raiser,EXCLUDED.watchers,EXCLUDED.due,EXCLUDED.status,true)
    """))
    conn.execute(text("""UPDATE di.evidence_tasks e SET status='cancelled' WHERE linked AND status<>'cancelled' AND NOT EXISTS
                         (SELECT 1 FROM di.tasks_links l WHERE l.task_id=e.task_id AND l.deleted_at IS NULL)"""))
    conn.execute(text("UPDATE di.evidence_tasks SET handled=false WHERE handled AND status<>'done'"))


def follow() -> int:
    """Open a case for each task marked done since the last look, and check the open ones again when a newer load is in.
    A case decided "wait for the figure" is followed by a new one when a load changes the answer."""
    from app.platform.actor import current_actor

    try:
        board.sync(engine().begin)
    except (BrainError, BrainUnavailable):
        logger.info("evidence_tasks_not_read")
    with engine().begin() as conn:
        copy_links(conn)
    active, done = figures.active_load()["id"], 0
    for row in all_rows("""SELECT task_id, handled FROM di.evidence_tasks WHERE status='done'
                           AND (NOT handled OR followed IS DISTINCT FROM :p) ORDER BY task_id""", {"p": active}):
        try:
            with engine().begin() as conn:
                done += follow_one(conn, current_actor(), row["task_id"], row["handled"])
                conn.execute(text("UPDATE di.evidence_tasks SET handled=true, followed=:p WHERE task_id=:t"),
                             {"p": active, "t": row["task_id"]})
        except Exception as error:  # noqa: BLE001 - one task never stops the others
            logger.warning("evidence_task_not_checked %s %s", row["task_id"], type(error).__name__)
    return done


def follow_one(conn, actor: Actor, task_id: str, handled: bool) -> int:
    last = last_on(task_id, conn)
    if last and last["decision"] and handled:
        if last["decision"]["what"] != "wait" or check_task(board.find(task_id, conn), last["reviewer"])["verdict"] == \
                last["verdict"]:
            return 0
    open_task(conn, actor, board.find(task_id, conn))
    return 1
