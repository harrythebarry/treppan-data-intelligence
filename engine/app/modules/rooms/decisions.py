"""A proposed decision, who agrees and who does not, and the tasks it raises once the room records it.

A decision rests on evidence, always. Its tasks are named when it is proposed, so people agree to the work as well as to
the words, and they are raised in Brain when the owner closes the room with that decision: by the closer, through the
tasks module, once each. Brain being away only delays them.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Iterable, Mapping
from datetime import date

from sqlalchemy import text

from app.db import all_rows, engine
from app.modules.tasks import service as tasks
from app.platform import audit
from app.platform.actor import Actor, acting_as
from app.platform.errors import DataError
from app.platform.outbox import has_figure
from app.platform.people import actor_for_person

from . import gate, notices, thread

logger = logging.getLogger(__name__)
TRIES = 12


# -- reading -----------------------------------------------------------------------------------------
def of_rooms(room_ids: Iterable[str], conn=None) -> dict[str, list[dict]]:
    """Every decision of these rooms, oldest first, with its answers and tasks."""
    rows = [dict(r, answers=[], tasks=[]) for r in all_rows(
        "SELECT * FROM di.rooms_decisions WHERE room_id = ANY(:ids) ORDER BY n", {"ids": list(room_ids)}, conn)]
    by_id = {r["id"]: r for r in rows}
    ids = {"ids": list(by_id)}
    if by_id:
        for a in all_rows("SELECT * FROM di.rooms_answers WHERE decision_id = ANY(:ids) ORDER BY at", ids, conn):
            by_id[a["decision_id"]]["answers"].append(a)
        for t in all_rows("SELECT * FROM di.rooms_decision_tasks WHERE decision_id = ANY(:ids) ORDER BY position", ids, conn):
            by_id[t["decision_id"]]["tasks"].append(t)
    out: dict[str, list[dict]] = {}
    for r in rows:
        out.setdefault(r["room_id"], []).append(r)
    return out


def split(decisions: list[dict]) -> tuple[dict | None, list[dict]]:
    """(the room's decision now, the ones recorded before it). A withdrawn one is set aside, not shown."""
    last = decisions[-1] if decisions else None
    live = last if last and not last["withdrawn_at"] else None
    return live, [d for d in decisions if d["recorded_at"] and d is not live]


def rests_on(d: Mapping) -> dict | None:
    """What the decision's evidence was computed from, or None when any of it (a document, a case) does not say: its
    words may then state what nothing here accounts for, and unknown must not be read as nothing needed."""
    return dict(d["reads"]) if d["reads"] and all(e.get("reads") for e in d["evidence"]) else None


def show(actor: Actor, d: Mapping) -> dict:
    evidence = thread.show_evidence(actor, d["evidence"])
    open_ = gate.covered(actor, d["reads"]) and not thread.closed_case(evidence)

    def words(said: str, by: str) -> str | None:
        return said if by == actor.id or open_ or not has_figure(said) else None

    said = words(d["text"], d["proposer"])
    out = {"text": said or "", "by": d["proposer"], "evidence": evidence,
           "agreed": [a["person"] for a in d["answers"] if a["agrees"]], "disagreed": []}
    if said is None:
        out["textHidden"] = True
    for a in d["answers"]:
        if not a["agrees"]:
            why = words(a["reason"], a["person"])
            out["disagreed"].append({"who": a["person"], "reason": why or "", **({} if why is not None else {"reasonHidden": True})})
    if d["recorded_at"]:
        out["recordedAt"] = d["recorded_at"]
    if d["tasks"]:
        out["tasks"] = [show_task(actor, t) for t in d["tasks"]]
    return out


def show_task(actor: Actor, t: Mapping) -> dict:
    """A task of the decision. Its target is on the room's own figure, which every member sees."""
    out = {"id": t["id"], "title": t["title"], "owner": t["owner"], "due": t["due"].isoformat(), "target": t["target"],
           "state": t["state"]}
    for key, column in (("direction", "direction"), ("task", "task_id"), ("problem", "problem")):
        if t[column]:
            out[key] = t[column]
    return out


# -- proposing and answering ----------------------------------------------------------------------------
def current(conn, room_id: str) -> dict | None:
    """The newest decision, withdrawn or not."""
    found = conn.execute(text("SELECT * FROM di.rooms_decisions WHERE room_id=:r ORDER BY n DESC LIMIT 1 FOR UPDATE"),
                         {"r": room_id}).mappings().first()
    return dict(found) if found else None


def live(conn, room_id: str) -> dict:
    """The decision on the table, or a refusal that says what it is instead."""
    d = current(conn, room_id)
    if d is None or d["withdrawn_at"]:
        raise DataError("not_found", "No decision is proposed in this room.")
    if d["recorded_at"]:
        raise DataError("is_record", "The decision is recorded: it is kept as it is.")
    return d


def check_tasks(items) -> None:
    for t in items:
        if not t.title:
            raise DataError("invalid", "Give each task a title.")
        if has_figure(t.title):
            raise DataError("figure_in_title", "A task’s title carries a figure. Put the number in its target.")
        if t.due < date.today():
            raise DataError("invalid", "Choose a due date from today on.")


def propose(conn, actor: Actor, room_id: str, body) -> None:
    room = gate.room(conn, actor, room_id, lock=True, change=True)
    if not body.text:
        raise DataError("invalid", "Write the decision.")
    held = current(conn, room_id)
    if held and not held["withdrawn_at"] and not held["recorded_at"]:
        raise DataError("has_decision", "A decision is already proposed. Its proposer can withdraw it.")
    if not body.evidence:
        raise DataError("needs_evidence", "A decision rests on the data: attach evidence first.")
    evidence, reads = thread.settle_evidence(conn, actor, room, body.evidence)
    check_tasks(body.tasks)
    for owner in {t.owner for t in body.tasks}:
        gate.person(owner)
    decision = conn.execute(text("""INSERT INTO di.rooms_decisions(room_id,text,proposer,evidence,reads)
                                    VALUES(:r,:t,:p,CAST(:e AS jsonb),CAST(:d AS jsonb)) RETURNING id"""),
                            {"r": room_id, "t": body.text, "p": actor.id, "e": json.dumps(evidence),
                             "d": json.dumps(reads)}).scalar_one()
    for position, t in enumerate(body.tasks):
        conn.execute(text("""INSERT INTO di.rooms_decision_tasks(decision_id,position,title,owner,due,target,direction)
                             VALUES(:d,:n,:t,:o,:due,:v,:dir)"""),
                     {"d": decision, "n": position, "t": t.title, "o": t.owner, "due": t.due, "v": t.target,
                      "dir": t.direction})
    gate.touch(conn, room_id, version=True, state="decision_proposed")
    notices.add(conn, room_id, "decision", decision, but=actor.id)
    audit.record(conn, "room.decision_proposed", "room", room_id,
                 after={"decision": decision, "evidence": [e["kind"] for e in evidence], "tasks": len(body.tasks)})


def answer(conn, actor: Actor, room_id: str, agrees: bool, reason: str | None = None) -> None:
    if not agrees and not reason:
        raise DataError("needs_reason", "Say why: a disagreement is kept with its reason.")
    gate.room(conn, actor, room_id, lock=True, change=True)
    d = live(conn, room_id)
    if d["proposer"] == actor.id:
        raise DataError("invalid", "You proposed it. Withdraw it if you no longer agree.")
    conn.execute(text("""INSERT INTO di.rooms_answers(decision_id,person,agrees,reason) VALUES(:d,:p,:a,:r)
                         ON CONFLICT (decision_id,person) DO UPDATE SET agrees=:a, reason=:r, at=now()"""),
                 {"d": d["id"], "p": actor.id, "a": agrees, "r": None if agrees else reason})
    gate.touch(conn, room_id, version=True)
    audit.record(conn, f"room.decision_{'agreed' if agrees else 'disagreed'}", "room", room_id, after={"decision": d["id"]})


def state_without(conn, room_id: str) -> str:
    """Where a room stands with no decision on the table."""
    said = conn.execute(text("SELECT 1 FROM di.rooms_messages WHERE room_id=:r AND deleted_at IS NULL LIMIT 1"),
                        {"r": room_id}).first()
    return "discussing" if said else "opened"


def withdraw(conn, actor: Actor, room_id: str) -> None:
    gate.room(conn, actor, room_id, lock=True, change=True)
    d = live(conn, room_id)
    if d["proposer"] != actor.id:
        raise DataError("not_owner", "Only who proposed the decision can withdraw it.")
    conn.execute(text("UPDATE di.rooms_decisions SET withdrawn_at=now() WHERE id=:d"), {"d": d["id"]})
    gate.touch(conn, room_id, version=True, state=state_without(conn, room_id))
    audit.record(conn, "room.decision_withdrawn", "room", room_id, after={"decision": d["id"]})


def restore(conn, actor: Actor, room_id: str) -> None:
    gate.room(conn, actor, room_id, lock=True, change=True)
    d = current(conn, room_id)
    if d is None:
        raise DataError("not_found", "No decision was withdrawn here.")
    if not d["withdrawn_at"]:
        raise DataError("has_decision", "Another decision is proposed now.")
    if d["proposer"] != actor.id:
        raise DataError("not_owner", "Only who proposed the decision can restore it.")
    if not gate.covered(actor, d["reads"]):
        raise DataError("out_of_scope", "Its evidence is outside your access now.")
    conn.execute(text("UPDATE di.rooms_decisions SET withdrawn_at=NULL WHERE id=:d"), {"d": d["id"]})
    gate.touch(conn, room_id, version=True, state="decision_proposed")
    audit.record(conn, "room.decision_restored", "room", room_id, after={"decision": d["id"]})


def record(conn, actor: Actor, room_id: str) -> None:
    """The room closes with its decision: it is on the record, and its tasks are to be raised. Inside the closing."""
    d = current(conn, room_id)
    if d is None or d["withdrawn_at"]:
        raise DataError("invalid", "Propose a decision first.")
    if d["recorded_at"]:
        return                      # reopened and closed again with the decision it had
    late = conn.execute(text("SELECT 1 FROM di.rooms_decision_tasks WHERE decision_id=:d AND due < :today LIMIT 1"),
                        {"d": d["id"], "today": date.today()}).first()
    if late:
        raise DataError("invalid", "A task of this decision was due before today. Withdraw the decision and propose it with a "
                                   "new date.")
    conn.execute(text("UPDATE di.rooms_decisions SET recorded_at=now(), recorded_by=:a WHERE id=:d"),
                 {"a": actor.id, "d": d["id"]})
    conn.execute(text("""UPDATE di.rooms_decision_tasks SET state='raising', raised_by=:a, next_at=now() WHERE decision_id=:d
                         AND state='proposed'"""), {"a": actor.id, "d": d["id"]})


# -- raising its tasks -------------------------------------------------------------------------------------
WAITING = """SELECT t.*, d.room_id, d.id AS decision, r.kpi, r.slice, r.title AS room_title FROM di.rooms_decision_tasks t
             JOIN di.rooms_decisions d ON d.id=t.decision_id JOIN di.rooms_rooms r ON r.id=d.room_id
             WHERE t.state='raising'"""


def raise_one(actor: Actor, t: Mapping) -> None:
    """One task of a recorded decision, raised by who closed the room. The same task always asks Brain for the same one,
    so trying again never makes two."""
    body = {"title": t["title"], "kpi": t["kpi"], "slice": t["slice"], "owner": t["owner"], "target": t["target"],
            "due": t["due"], "evidence": {"what": "The figure reaches its target, as the room decided", "where": [],
                                          "draftedFrom": "room"},
            "room": t["room_id"], "direction": t["direction"], "where": "", "watchers": []}
    values: dict
    try:
        link = tasks.prepare(actor, body, f"room-decision:{t['id']}")
        with engine().begin() as conn:
            made = tasks.create(conn, actor, link["id"])
        values = {"state": "raised", "task_id": made["id"], "problem": None, "next_at": None}
    except DataError as error:
        again = error.code == "data_unavailable" and t["attempts"] + 1 < TRIES
        values = {"state": "raising" if again else "refused", "task_id": None, "problem": error.message, "next_at": None}
    with engine().begin() as conn:
        changed = conn.execute(text("""UPDATE di.rooms_decision_tasks SET state=:state, task_id=:task_id, problem=:problem,
                                         attempts=attempts+1,
                                         next_at=CASE WHEN :state='raising'
                                                 THEN now() + make_interval(mins => LEAST(60, 1 << attempts)) END
                                       WHERE id=:id AND state='raising'"""),
                               {k: v for k, v in values.items() if k != "next_at"} | {"id": t["id"]}).rowcount
        if changed:
            gate.touch(conn, t["room_id"])
            if values["state"] != "raising":
                audit.record(conn, f"room.task_{values['state']}", "room", t["room_id"],
                             after={"decision": t["decision"], "task": values["task_id"]})


def raise_for(actor: Actor, room_id: str) -> None:
    """Right after the room closed. What cannot be raised now is tried again on the clock."""
    for t in all_rows(WAITING + " AND d.room_id=:r AND t.raised_by=:a ORDER BY d.n, t.position",
                      {"r": room_id, "a": actor.id}):
        raise_one(actor, t)


def raise_waiting() -> int:
    """On the clock: the tasks Brain was away for, as the person who closed the room."""
    rows = all_rows(WAITING + " AND t.next_at <= now() ORDER BY t.next_at LIMIT 20")
    for t in rows:
        try:
            actor = actor_for_person(t["raised_by"])
        except Exception:
            logger.info(json.dumps({"event": "room_tasks_wait_for_brain", "room": t["room_id"]}))
            return 0
        with acting_as(actor):
            raise_one(actor, t)
    return len(rows)


# -- tasks raised from the room ----------------------------------------------------------------------------
def raised(room_ids: Iterable[str], conn=None) -> dict[str, list[dict]]:
    """Tasks that name these rooms and were raised by somebody who was in them: a room in a task is only a word somebody
    sent, so a stranger cannot put a task on a room's record."""
    out: dict[str, list[dict]] = {}
    for link in all_rows(tasks.LINKS + """ AND room = ANY(:ids) AND EXISTS (SELECT 1 FROM di.rooms_members m
                                             WHERE m.room_id=di.tasks_links.room AND m.person=di.tasks_links.raiser)
                                           ORDER BY created_at, id""", {"ids": list(room_ids)}, conn):
        out.setdefault(link["room"], []).append(dict(link))
    return out


def show_raised(links: list[Mapping]) -> list[dict]:
    state = tasks.states(links)
    return [{"id": k["task_id"], "title": k["title"], "state": state[k["id"]], "owner": k["owner"],
             "due": k["due"].isoformat()} for k in links]
