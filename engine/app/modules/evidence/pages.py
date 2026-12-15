"""A Brain task as Evidence shows it: its figure, how we will know it is done, and where its case stands. Brain holds
the task itself (its description, priority, files and comments), so none of that is repeated here."""

from __future__ import annotations

from collections.abc import Iterable, Mapping

from app.db import all_rows
from app.modules.figures import service as figures
from app.modules.tasks import reading
from app.modules.tasks import service as tasks
from app.platform.actor import Actor
from app.platform.errors import DataError

from . import board, cases, checking, descriptions
from .checking import name_of
from .verdicts import CANNOT_CHECK, CONTRADICTED, SUPPORTED

MOST = 200
SETTLED = {"accept": "verified", "override": "done_override", "reopen": "in_progress"}


def state_of(t: Mapping, case: Mapping | None) -> str:
    """The app's task state. Done in Brain is not closed here until its figure follows or somebody has decided its
    case; what the reviewer decided stands over the figure."""
    if t["status"] == "cancelled":
        return "not_verified"
    if t["status"] != "done":
        return t["status"]
    return by_case(case) or ("verified" if t["link"] and t["link"]["brain_state"] == "verified" else "awaiting_evidence")


def by_case(case: Mapping | None) -> str | None:
    """What a finished task's case says of it; None when it leaves that to the figure."""
    if case and case["decision"]:
        what = case["decision"]["what"]
        return None if what == "wait" else SETTLED.get(what, "awaiting_evidence")
    if case and case["verdict"] == CANNOT_CHECK and any(c["about"] == "description" for c in case["checks"]):
        return "not_verified"
    return None


def last_cases(ids: Iterable[str]) -> dict[str, dict]:
    """{task: its open case, else its newest}."""
    return {r["task_id"]: r for r in all_rows(f"""{cases.JOINED.replace('SELECT c.*', 'SELECT DISTINCT ON (c.task_id) c.*', 1)}
        WHERE c.task_id = ANY(:ids) AND c.kind='task_done' AND c.deleted_at IS NULL
        ORDER BY c.task_id, (c.decision IS NULL) DESC, c.created_at DESC""", {"ids": list(ids)})}


def settled(ids: Iterable[str]) -> dict[str, str]:
    """{task: its state} for finished tasks whose case says it, so that every page says the same of them."""
    return {task: said for task, case in last_cases(ids).items() if (said := by_case(case))}


def fetch(actor: Actor, ref: str) -> dict:
    """The task, or not_found: the same for one that is not there and one this person may not see."""
    t = board.find(ref)
    d = descriptions.current(t)
    case = last_cases([t["id"]]).get(t["id"])
    if not board.visible(actor, t, (d["confirm"] if d else None, case["reviewer"] if case else None)):
        raise DataError("not_found", "No such task.")
    return t


# -- the gate --------------------------------------------------------------------------------------------
PART = {SUPPORTED: "met", CONTRADICTED: "not_met"}


def gate(actor: Actor, t: Mapping, d: Mapping | None, case: Mapping | None, opens: bool) -> dict | None:
    """What has to hold before the task counts as done: what its case checks, then its reviewer."""
    if not t["link"] and d is None:
        return None
    reviewer = case["reviewer"] if case else board.reviewer_of(t)
    held = [c for c in (case["checks"] if case else []) if c["about"] != "description"]
    parts = []
    if t["link"]:
        label = figures._model(figures.active_load()).measures[t["link"]["kpi"]]["label"]
        check = next((c for c in held if c["figure"]), None)
        parts.append({"key": "figure", "label": f"{label} reaches its target",
                      "state": PART.get(check["verdict"], "waiting") if check else "waiting",
                      "why": "Checked when the task is marked done." if check is None else
                      check["text"] if opens else cases.CLOSED_CHECK})
    looked = [p for p in (d["places"] if d else []) if not (t["link"] and p["kind"] in ("figure", "ledger"))]
    if looked:
        records = [c for c in held if not c["figure"]]
        missing = [c["text"] for c in records if c["verdict"] != SUPPORTED]
        parts.append({"key": "evidence", "label": f"Evidence found in: {', '.join(p['label'] for p in looked)}",
                      "state": "waiting" if not records else "not_met" if missing else "met",
                      "why": "Checked when the task is marked done." if not records else
                      " ".join(missing) or "Each place named holds a record with its words."})
    accepted = bool(case and case["decision"] and case["decision"]["what"] in cases.FINAL)
    parts.append({"key": "reviewer", "label": f"{name_of(reviewer) or 'The reviewer'} accepts",
                  "state": "met" if accepted else "waiting", "why": "Accepted." if accepted else "Not decided yet."})
    missing = [p for p in parts if p["state"] != "met"]
    return {"definition": {"figure": bool(t["link"]), "evidence": bool(looked), "reviewer": reviewer},
            "status": {"parts": parts, "met": not missing, "missing": missing}}


def figure_of(t: Mapping, opens: bool) -> dict | None:
    link = t["link"]
    if not link:
        return None
    out = {"kpi": link["kpi"], "slice": link["slice"], "direction": "up" if link["op"] == "gte" else "down", "visible": opens}
    if opens:
        pub = figures.active_load()
        measure = figures._model(pub).measures[link["kpi"]]
        now, said = checking.on_the_loads(link, pub)
        out |= {"label": measure["label"], "unit": figures.unit_of(measure), "target": float(link["target"]),
                "load": figures.present_load(pub), "twoLoadsAgree": said[:2] == ["met", "met"]}
        if period := reading.when(link["request"]):
            out["period"] = period
        if link["raised_value"] is not None:
            out["atRaise"] = float(link["raised_value"])
        if now is not None:
            out["now"] = now
    return out


# -- the page ---------------------------------------------------------------------------------------------
def present(actor: Actor, t: Mapping, case: Mapping | None, full: bool = True) -> dict:
    d = descriptions.current(t) if full else None
    place, _, area = (t["place"] or "").partition(" › ")
    out = {"id": t["id"], "title": t["title"], "project": place, "owner": t["owner"] or "", "raiser": t["raiser"] or "",
           "watchers": list(t["watchers"]), "due": t["due"].isoformat() if t["due"] else "", "state": state_of(t, case),
           "url": t["url"], "fromBrain": True, "reviewer": case["reviewer"] if case else t["raiser"] or t["owner"] or "",
           "priority": "none", "labels": [], "description": "", "subtasks": [], "links": [], "files": [], "comments": [],
           "activity": [], "descriptionHistory": [], "createdBy": t["raiser"] or "", "createdAt": t["since"],
           "updatedAt": t["since"], "version": 1, "markedDone": t["status"] == "done",
           "may": {"edit": False, "comment": False, "describe": descriptions.may_write(actor, t),
                   "check": t["status"] == "done" and may_check(actor, t, case)}}
    if area:
        out["area"] = area
    opens = bool(t["link"]) and reading.opens(actor, figures.active_load(), t["link"], board.involved(actor, t))
    if case and cases_open(actor, t, case):
        out["caseId"] = case["id"]
    if case and case["decision"]:
        said = {"by": case["decision"]["by"], "at": case["decision"]["at"]}
        if case["decision"]["what"] == "accept":
            out["accepted"] = said
        elif case["decision"]["what"] == "override":
            out["override"] = said | {"reason": cases.said(case["decision"].get("reason"), opens or not t["link"]) or ""}
    elif case and case["override_request"]:
        out["overrideRequest"] = case["override_request"] | {
            "reason": cases.said(case["override_request"]["reason"], opens or not t["link"])}
    if not full:
        return out
    out["reviewer"] = case["reviewer"] if case else board.reviewer_of(t)
    if kpi := figure_of(t, opens):
        out["kpi"] = kpi
    if rule := gate(actor, t, d, case, opens):
        out["gate"] = rule
    out["descriptionHistory"] = descriptions.history(t["id"])
    out["activity"] = activity(t)
    return out


def cases_open(actor: Actor, t: Mapping, case: Mapping) -> bool:
    return actor.id in (case["reviewer"], case["claimant"]) or (
        actor.has("evidence") and (actor.scope == "*" or board.involved(actor, t)))


def may_check(actor: Actor, t: Mapping, case: Mapping | None) -> bool:
    return actor.id in (t["owner"], t["raiser"], case["reviewer"] if case else None)


def activity(t: Mapping) -> list[dict]:
    """In names and directions, oldest first: the page turns them round."""
    out = []
    if t["since"]:
        out.append({"id": "raised", "at": t["since"], "actor": t["raiser"] or "", "text": "Raised the task."})
    # Each version was replaced by whoever wrote the one after it (the newest is the description as it stands).
    held, versions = descriptions.held(t["id"]), descriptions.history(t["id"])
    writers = [(held["deleted_by"] or held["updated_by"]) if held else "", *(h["by"] for h in versions)]
    out += [{"id": f"described-{i}", "at": h["at"], "actor": writers[i] or "", "text": "Changed how we will know it is done."}
            for i, h in enumerate(versions)]
    for row in all_rows("""SELECT * FROM di.evidence_cases WHERE task_id=:t AND kind='task_done' AND deleted_at IS NULL""",
                        {"t": t["id"]}):
        out.append({"id": row["id"], "at": row["created_at"], "actor": t["owner"] or "",
                    "text": "Marked done. Its evidence was checked."})
        if asked := row["override_request"]:
            out.append({"id": f"{row['id']}-asked", "at": asked["at"], "actor": asked["by"],
                        "text": "Asked the reviewer to accept it anyway."})
        if row["decision"]:
            out.append({"id": f"{row['id']}-decided", "at": row["decision"]["at"], "actor": row["decision"]["by"],
                        "text": f"{cases.TOLD[row['decision']['what']]}."})
    return sorted(out, key=lambda a: str(a["at"]))


def page(actor: Actor, ref: str) -> dict:
    t = fetch(actor, ref)
    return present(actor, t, last_cases([t["id"]]).get(t["id"]))


def listed(actor: Actor) -> list[dict]:
    """The tasks this person may open here: their own, and with a role at the group every one that `visible` opens."""
    found = {r["task_id"]: board.from_link(r) for r in all_rows(tasks.LINKS + " ORDER BY created_at DESC")}
    for r in all_rows("SELECT * FROM di.evidence_tasks WHERE NOT linked AND status<>'cancelled' ORDER BY since DESC NULLS LAST"):
        found.setdefault(r["task_id"], board.from_row(r))
    whole = actor.scope == "*" and actor.has("evidence")
    mine = [t for t in found.values() if board.involved(actor, t) or (whole and board.visible(actor, t))][:MOST]
    last = last_cases(t["id"] for t in mine)
    return [present(actor, t, last.get(t["id"]), full=False) for t in mine]


def tracked(actor: Actor) -> list[dict]:
    """The tasks tied to a figure that this person may open, as the tasks module cuts them, with where each case stands."""
    rows = tasks.tracked_tasks(actor)
    last = last_cases(r["id"] for r in rows)
    raw = {r["task_id"]: board.from_link(r) for r in all_rows(tasks.LINKS + " AND task_id = ANY(:ids)",
                                                              {"ids": [r["id"] for r in rows]})}
    rows = [r for r in rows if r["id"] in raw and board.visible(
        actor, raw[r["id"]], (last[r["id"]]["reviewer"],) if r["id"] in last else ())]
    for r in rows:
        if r["id"] in last:
            t = raw[r["id"]]
            r["state"] = state_of(t, last[r["id"]])
            if cases_open(actor, t, last[r["id"]]):
                r["caseId"] = last[r["id"]]["id"]
    return rows
