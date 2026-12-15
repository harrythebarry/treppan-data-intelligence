"""Raise a task in Brain from a figure, and read the tasks tied to one (decision D7). See harness/memory/tasks-api.md.

The link is written first, with an id made from the request's idempotency key; then Brain makes the task under that same
key; then the link is confirmed. Wherever it breaks, a retry finds the same link and the same task, and the worker's
sweep settles what nobody retried."""

from __future__ import annotations

import json
from collections.abc import Mapping
from datetime import date
from uuid import NAMESPACE_URL, uuid5

from sqlalchemy import text

from app.brain import (
    BrainConflict,
    BrainError,
    BrainForbidden,
    BrainInvalid,
    BrainUnavailable,
    Task,
    TaskRequest,
    brain,
)
from app.db import all_rows, engine, one
from app.domain import model_for
from app.modules.access import service as access
from app.modules.figures import service as figures
from app.modules.figures.domains import sees_measure
from app.modules.home import service as home
from app.modules.lens import signals, watches
from app.modules.lens.audience import Directory, owners_of
from app.modules.lens.words import plain
from app.platform import audit, lifecycle
from app.platform.actor import Actor
from app.platform.errors import DataError
from app.platform.outbox import guard_words
from app.platform.schedule import register

from . import reading, verify

lifecycle.register("kpi_tag", "di.tasks_links", name_column="title")
PLAN = {"COLLECTIONS_ACTUAL": "COLLECTIONS_PLAN", "PROJECT_ACTUAL_COST": "PROJECT_BUDGET"}
AREA = {"receivables": "Receivables", "cash": "Treasury", "vat": "Tax", "payables": "Payables"}
FINANCE_OPS = "finance operations"
OPEN_STATES = ("open", "in_progress", "awaiting_evidence")


# -- reading ------------------------------------------------------------------------------------
def state_of(link: Mapping) -> str:
    """The app's task state. Done in Brain is not closed here until the figure agrees."""
    status, state = link["brain_status"], link["brain_state"]
    if status == "cancelled":
        return "not_verified"
    if status == "done":
        return "verified" if state == "verified" else "awaiting_evidence"
    return status


_settled: list = []


def register_settled(source) -> None:
    """`source(task ids) -> {task id: state}`: what a reviewer decided of finished tasks. Evidence registers it."""
    _settled[:] = [source]


def states(links: list[Mapping]) -> dict:
    """{link id: the app's state}. A finished task waits for its figure, or for its reviewer, whichever closes it first;
    what the reviewer decided stands."""
    out = {k["id"]: state_of(k) for k in links}
    waiting = [k for k in links if k["brain_status"] == "done"]
    if waiting and _settled:
        decided = _settled[0]([k["task_id"] for k in waiting])
        out |= {k["id"]: decided[k["task_id"]] for k in waiting if k["task_id"] in decided}
    return out


_rooms: list = []


def register_rooms(source) -> None:
    """`source(actor, room ids) -> those they may open`. Rooms registers it."""
    _rooms[:] = [source]


def behind(actor: Actor, links: list[Mapping]) -> set[str]:
    """Which rooms and signals behind these tasks the person may open. That a discussion is behind a task is the room's
    to say."""
    asked = {k["room"] for k in links if k["room"]}
    out = set(_rooms[0](actor, asked)) if asked and _rooms else set()
    found = [r for i in {k["signal_id"] for k in links if k["signal_id"]} if (r := signals.row_of(str(i)))]
    names = signals.names_now() if found else None
    return out | {str(r["id"]) for r in found if signals.readable(actor, r, names)}


def involved(actor: Actor, link: Mapping) -> bool:
    return actor.id in (link["owner"], link["raiser"], *(link["watchers"] or []))


def open_to(actor: Actor, link: Mapping) -> bool:
    """Whether this person may know of the task: it is theirs, or its figure's domain is open to them where it is. Seeing
    the figure only through a task of their own opens that task and never another on the same figure, and whoever sees one
    company of the group is not told of a task on the group's figure: its state says whether that reached its target."""
    return involved(actor, link) or figures.sees_rows(actor, link["kpi"], link["slice"], reading.scope_of(link["request"]),
                                                      refs=[])


def present(actor: Actor, link: Mapping, value: float | None, pub=None, state: str | None = None,
            opens: set[str] | None = None) -> dict:
    """A task as this person sees it: its figures only when every row of them is open to this person."""
    out = {"id": link["task_id"], "kpi": link["kpi"], "slice": link["slice"], "owner": link["owner"],
           "raiser": link["raiser"], "watchers": link["watchers"], "title": link["title"], "project": link["place"],
           "due": link["due"].isoformat(), "state": state or states([link])[link["id"]], "direction": "min" if link["op"] == "gte" else "max",
           "dataState": link["brain_state"], "url": link["task_url"], "link": str(link["id"]), "version": link["version"]}
    opens = behind(actor, [link]) if opens is None else opens
    if link["room"] in opens:
        out["room"] = link["room"]
    if str(link["signal_id"]) in opens:
        out["signal"] = str(link["signal_id"])
    if reading.opens(actor, pub or figures.active_load(), link, involved(actor, link)):
        out["target"] = float(link["target"])
        if period := reading.when(link["request"]):
            out["period"] = period
        if link["raised_value"] is not None:
            out["atRaise"] = float(link["raised_value"])
        if value is not None:
            out["now"] = value
    return out


LINKS = "SELECT * FROM di.tasks_links WHERE status='linked' AND deleted_at IS NULL"


def values_now(links: list[Mapping]) -> dict:
    """Each link's figure on the active load: from its check, else (the load it was raised on) its value then, else read."""
    if not links:
        return {}
    pub = figures.active_load()
    checked = {r["link_id"]: r["value"] for r in all_rows(
        "SELECT link_id, value FROM di.tasks_checks WHERE publication_id=:p AND link_id = ANY(:ids)",
        {"p": pub["id"], "ids": [k["id"] for k in links]})}
    out = {}
    for link in links:
        if link["id"] in checked:
            value = checked[link["id"]]
        elif str(link["raised_publication_id"]) == str(pub["id"]):
            value = link["raised_value"]
        else:
            value = reading.read(pub, link["kpi"], link["request"])
        out[link["id"]] = None if value is None else float(value)
    return out


def answer(actor: Actor, links: list[Mapping]) -> list[dict]:
    values, pub, state, opens = values_now(links), figures.active_load(), states(links), behind(actor, links)
    return [present(actor, link, values[link["id"]], pub, state[link["id"]], opens) for link in links]


def tracked_tasks(actor: Actor, kpi: str | None = None, slice_: str | None = None, open_: bool = False) -> list[dict]:
    """Tasks tied to a figure: the person's own, and those on figures open to them. `kpi` and `slice_` narrow it to a figure."""
    if slice_:
        try:
            slice_ = figures.locate(figures.active_load(), slice_)[0]
        except DataError:
            return []
    links = [r for r in all_rows(LINKS + " AND (CAST(:k AS text) IS NULL OR kpi=:k) ORDER BY created_at DESC, id", {"k": kpi})
             if not slice_ or figures.fold(r["slice"]) == figures.fold(slice_)]
    if open_:
        state = states(links)
        links = [r for r in links if state[r["id"]] in OPEN_STATES]
    return answer(actor, [r for r in links if open_to(actor, r)])


def open_tasks_on(actor: Actor, kpi: str, slice_: str = figures.GROUP) -> list[dict]:
    """Open tasks already on this KPI and slice: offered before a new one is raised."""
    return tracked_tasks(actor, kpi, slice_, open_=True)


def link_of(task_id: str, conn=None) -> dict | None:
    """The raw link of a Brain task (kpi, slice, request, op, target, people), for other modules. No access is applied:
    show it through `task` or after `open_to`."""
    found = one(LINKS + " AND (task_id=:t OR id::text=:t)", {"t": task_id}, conn)
    return dict(found) if found else None


def task(actor: Actor, task_id: str) -> dict:
    """One tracked task, or not_found for somebody it does not concern."""
    link = link_of(task_id)
    if link is None or not open_to(actor, link):
        raise DataError("not_found", "No such task.")
    return answer(actor, [link])[0]


def verdict(task_id: str) -> dict | None:
    """What the newest load that checked this task said: {verdict, load, asOf, state}. None before the first check."""
    link = link_of(task_id)
    if link is None:
        return None
    last = one("SELECT * FROM di.tasks_checks WHERE link_id=:l ORDER BY as_of DESC, at DESC LIMIT 1", {"l": link["id"]})
    return None if last is None else {"verdict": last["verdict"], "load": str(last["publication_id"]),
                                      "asOf": last["as_of"], "state": link["brain_state"]}


# -- suggesting -----------------------------------------------------------------------------------
def places(kpi: str, request: Mapping, slice_: str) -> tuple[list[dict], str | None]:
    """(projects with their work areas, the suggested one first; the suggested work area)."""
    _, mappings = access.read_state()
    org = brain().org()
    code, business = request["page"].get("project"), request["page"].get("business")
    grant = figures.locate(figures.active_load(), slice_)[2]
    business = business or (grant.business if grant else None)
    by_code = {m["brain_id"] for m in mappings if m["kind"] == "project" and code and code in (m["projects"] or [])}
    companies = {m["brain_id"] for m in mappings if m["kind"] == "company" and m["business"] == business}

    def rank(p) -> int:
        if p.id in by_code:
            return 0
        ops = figures.fold(p.name).startswith(FINANCE_OPS)
        if p.company_id in companies:
            return 1 if ops else 2
        return 3 if ops else 4

    shown = sorted((p for p in org.projects if not p.archived), key=lambda p: (rank(p), p.name, p.id))
    company = {c.id: c.name for c in org.companies}
    wanted = AREA.get(figures.domain_of(kpi), "Close")
    first = shown[0] if shown else None
    area = next((a.id for a in first.work_areas if a.name == wanted), None) if first else None

    def named(p) -> str:
        """Finance operations carries its company, unless its own name already says it."""
        of = company.get(p.company_id) or ""
        say = of and figures.fold(p.name).startswith(FINANCE_OPS) and figures.fold(of) not in figures.fold(p.name)
        return f"{p.name}, {of}" if say else p.name

    return [{"id": p.id, "name": named(p),
             "areas": [{"id": a.id, "name": a.name} for a in p.work_areas]} for p in shown], area


def goal_on(kpi: str) -> dict | None:
    """The line a running lens holds this KPI to. Shown only to whoever has View on the KPI."""
    found = one("""SELECT goal FROM di.lens_lenses WHERE kpi=:k AND status='active' AND deleted_at IS NULL
                   AND goal->>'op' IN ('min','max') ORDER BY origin DESC, created_at LIMIT 1""", {"k": kpi})
    return found["goal"] if found else None


def target_for(actor: Actor, pub, kpi: str, slice_: str, request: Mapping, signal: Mapping | None
               ) -> tuple[float | None, str | None]:
    """(the target, min or max) where one exists: the signal's line, a lens's goal, or the plan. Else the person says. A
    lens's goal takes View on the KPI and a plan is a figure of its own: a task on one opens neither."""
    if signal and signal["objective"] is not None and not signal["measure"]:
        return float(signal["objective"]), (goal_on(kpi) or {}).get("op")
    if (goal := goal_on(kpi)) and sees_measure(actor, kpi):
        return float(goal["value"]), goal["op"]
    if kpi in PLAN:
        plan = reading.read(pub, PLAN[kpi], request) if figures.sees(actor, PLAN[kpi], slice_) else None
        return plan, "min" if kpi == "COLLECTIONS_ACTUAL" else "max"
    return None, None


def direction_of(measure: Mapping, asked: str | None, known: str | None, target: float, value: float | None) -> str:
    if asked or known:
        return asked or known  # type: ignore[return-value]
    good = measure.get("good", "up")
    if good in ("up", "down"):
        return "min" if good == "up" else "max"
    return "min" if value is None or target >= value else "max"


def signal_for(actor: Actor, signal_id: str | None) -> dict | None:
    if not signal_id:
        return None
    with engine().connect() as conn:
        return signals.fetch(conn, actor, signal_id)


def suggest(actor: Actor, kpi: str, slice_: str, signal_id: str | None = None) -> dict:
    """What a new task on this figure starts from: the open tasks there, where it goes, whose it is, its target."""
    pub, signal = figures.active_load(), signal_for(actor, signal_id)
    if signal:
        kpi, slice_ = signal["kpi"], signal["slice"]
    name, request = reading.freeze(actor, pub, kpi, slice_, signal["month"] if signal else None)
    measure = model_for(pub["semantic_version"]).measures[kpi]
    target, op = target_for(actor, pub, kpi, name, request, signal)
    up = (op or ("max" if measure.get("good") == "down" else "min")) == "min"
    out = {"kpi": kpi, "slice": name, "open": open_tasks_on(actor, kpi, name), "owners": [], "projects": [],
           "direction": "min" if up else "max",
           "title": plain(f"{'Raise' if up else 'Lower'} {measure['label']}" + ("" if name == figures.GROUP else f" at {name}"))}
    if target is not None:
        out["target"] = target
    people = Directory()
    out["owners"] = owners_of(people, measure["owner"], lambda a: figures.sees_rows(a, kpi, name, reading.scope_of(request)))
    if name != figures.GROUP:
        out["owners"] += [p for p in people.lead_of(name) if p not in out["owners"]]
    if out["owners"]:
        out["owner"] = out["owners"][0]
    try:
        out["projects"], area = places(kpi, request, name)
    except (BrainError, BrainUnavailable):
        return out
    if out["projects"]:
        out["project"] = out["projects"][0]["id"]
        if area:
            out["workArea"] = area
    return out


# -- raising --------------------------------------------------------------------------------------
def resolve_place(body: Mapping, kpi: str, request: Mapping, slice_: str) -> tuple[str, str | None, str]:
    """(project id, work area id, its words) from ids, or from the words of `where` ("Project › Area")."""
    shown, area = places(kpi, request, slice_)
    if not shown:
        raise DataError("invalid", "Brain has no project for this task.")
    if body.get("project"):
        chosen = next((p for p in shown if p["id"] == body["project"]), None)
        if chosen is None:
            raise DataError("invalid", "No such project in Brain.")
        area = body.get("workArea")
        if area and area not in {a["id"] for a in chosen["areas"]}:
            raise DataError("invalid", "That work area is not in this project.")
    else:
        named, _, part = (body.get("where") or "").partition("›")
        wanted = figures.fold(named)
        chosen = next((p for p in shown if wanted and wanted in (figures.fold(p["name"]), figures.fold(p["name"].split(",")[0]))),
                      None)
        if wanted and chosen is None:
            raise DataError("invalid", "No project in Brain by that name.")
        if part.strip():
            area = next((a["id"] for a in (chosen or shown[0])["areas"] if figures.fold(a["name"]) == figures.fold(part)), None)
        elif chosen and chosen["id"] != shown[0]["id"]:
            area = None
        chosen = chosen or shown[0]
    area_name = next((a["name"] for a in chosen["areas"] if a["id"] == area), None)
    return chosen["id"], area, chosen["name"] + (f" › {area_name}" if area_name else "")


def prepare(actor: Actor, body: Mapping, key: str) -> dict:
    """Check what was asked and write the link, unconfirmed. The same person and key always give the same link."""
    title = body["title"].strip()
    if not title:
        raise DataError("invalid", "Give the task a title.")
    guard_words(title)
    if body.get("target") is None:
        raise DataError("needs_target", "Give the task a target.")
    if not body["evidence"].get("what"):
        raise DataError("invalid", "Say how we will know it is done.")
    if body["due"] < date.today():
        raise DataError("invalid", "Choose a due date from today on.")
    pub, signal = figures.active_load(), signal_for(actor, body.get("signal"))
    month = signal["month"] if signal and signal["kpi"] == body["kpi"] and signal["slice"] == body["slice"] else None
    if body["kpi"] not in model_for(pub["semantic_version"]).measures:
        raise DataError("not_found", "That figure is not in the catalogue.")
    name, request = reading.freeze(actor, pub, body["kpi"], body["slice"], month)
    value = reading.read(pub, body["kpi"], request)
    measure = model_for(pub["semantic_version"]).measures[body["kpi"]]
    op = direction_of(measure, body.get("direction"), (goal_on(body["kpi"]) or {}).get("op"), body["target"], value)
    try:
        project, area, words = resolve_place(body, body["kpi"], request, name)
    except (BrainError, BrainUnavailable) as error:
        raise away() from error
    link = {"id": str(uuid5(NAMESPACE_URL, f"tdi-task:{actor.id}:{key}")), "title": title, "kpi": body["kpi"], "slice": name,
            "request": json.dumps(request), "op": "gte" if op == "min" else "lte", "target": body["target"],
            "raised_value": value, "raised_publication_id": pub["id"], "raised_as_of": pub["as_of"], "project_id": project,
            "place": words, "work_area_id": area, "parent_task_id": body.get("parent"), "owner": body["owner"],
            "raiser": actor.id, "watchers": json.dumps(sorted(set(body.get("watchers") or []) - {body["owner"], actor.id})),
            "due": body["due"], "room": body.get("room"), "signal_id": signal["id"] if signal else None,
            "playbook": body.get("playbook"), "evidence": json.dumps(body["evidence"]), "created_by": actor.id}
    marks = ",".join(f"CAST(:{k} AS jsonb)" if k in ("request", "watchers", "evidence") else f":{k}" for k in link)
    again = ",".join(f"{k}=EXCLUDED.{k}" for k in link if k != "id")
    with engine().begin() as conn:
        conn.execute(text(f"""INSERT INTO di.tasks_links({','.join(link)}) VALUES({marks})
                              ON CONFLICT (id) DO UPDATE SET {again}, updated_at=now()
                              WHERE di.tasks_links.status='pending'"""), link)
    return link


def away() -> DataError:
    return DataError("data_unavailable", "Brain did not answer. Nothing was raised twice: try again in a moment.")


def create(conn, actor: Actor, link_id: str) -> dict:
    """Make the task in Brain as this person, and confirm the link."""
    link = one("SELECT * FROM di.tasks_links WHERE id=:id FOR UPDATE", {"id": link_id}, conn)
    if link["status"] == "pending":
        try:
            made = brain().create_task(actor.id, TaskRequest(
                link_id=link_id, project_id=link["project_id"], owner_id=link["owner"], due_date=link["due"],
                title=link["title"], work_area_id=link["work_area_id"], parent_task_id=link["parent_task_id"],
                watchers=tuple(link["watchers"])), idempotency_key=link_id)
        except BrainForbidden as error:
            raise DataError("forbidden", "Brain does not let you raise a task in this project.") from error
        except BrainConflict as error:
            raise DataError("invalid", "This request was already used for another task.") from error
        except BrainInvalid as error:
            raise DataError("invalid", error.message or "Brain refused the task.") from error
        except (BrainError, BrainUnavailable) as error:
            raise away() from error
        link = confirm(conn, link_id, made)
    return present(actor, link, None if link["raised_value"] is None else float(link["raised_value"]))


def confirm(conn, link_id: str, made: Task) -> dict:
    link = conn.execute(text("""UPDATE di.tasks_links SET status='linked', task_id=:t, task_url=:u, brain_status=:s,
                                   brain_state=:d, owner=COALESCE(:o,owner), watchers=CAST(:w AS jsonb), synced_at=now(),
                                   updated_at=now() WHERE id=:id AND status='pending' RETURNING *"""),
                        {"t": made.id, "u": made.url, "s": made.status, "d": made.data_state, "o": made.owner_id,
                         "w": json.dumps(list(made.watchers)), "id": link_id}).mappings().one()
    audit.record(conn, "task.raised", "task", made.id, after={k: str(link[k]) for k in (
        "kpi", "slice", "owner", "raiser", "project_id", "due")})
    return dict(link)


def watch(conn, actor: Actor, task_id: str) -> dict:
    """The person follows a task. Brain decides whether they may."""
    link = link_of(task_id, conn)
    if link is None or not open_to(actor, link):
        raise DataError("not_found", "No such task.")
    if not involved(actor, link):
        try:
            after = brain().add_watcher(actor.id, link["task_id"], actor.id)
        except BrainForbidden as error:
            raise DataError("forbidden", "Brain does not let you open this task’s project.") from error
        except (BrainError, BrainUnavailable) as error:
            raise away() from error
        verify.mirror(conn, after)
        audit.record(conn, "task.watched", "task", link["task_id"])
        link = link_of(task_id, conn) or link
    return present(actor, link, values_now([link])[link["id"]])


# -- what the rest of the app asks --------------------------------------------------------------
def tracked_refs(actor: Actor) -> list[dict]:
    """The person's own tasks on a figure: what the Tracked level opens to them."""
    return [{"id": r["task_id"], "kpi": r["kpi"], "slice": r["slice"], "owner": r["owner"], "raiser": r["raiser"],
             "watchers": r["watchers"]} for r in all_rows(
                 LINKS + """ AND brain_status<>'cancelled' AND (owner=:me OR raiser=:me OR watchers ? :me)
                             ORDER BY created_at DESC""", {"me": actor.id})]


def around(actor: Actor, kpi: str, slice_: str) -> tuple[list[dict], int]:
    """The tasks on a figure this person may know of, and how many more there are on rows that are open to them. One on
    the group's figure is not mentioned to somebody who sees one company of it."""
    links = [r for r in all_rows(LINKS + " AND kpi=:k ORDER BY created_at DESC", {"k": kpi})
             if figures.fold(r["slice"]) == figures.fold(slice_)]
    mine = [r for r in links if open_to(actor, r)]
    known = {r["id"] for r in mine}
    more = sum(r["id"] not in known and figures.sees_rows(actor, kpi, slice_, reading.scope_of(r["request"])) for r in links)
    return [{"kind": "task", "id": r["task_id"], "title": r["title"]} for r in mine], more


def needs(actor: Actor) -> list[dict]:
    """My finished tasks whose figure has not followed."""
    rows = all_rows(LINKS + " AND owner=:me AND brain_status='done' AND brain_state='awaiting_figure'", {"me": actor.id})
    state = states(rows)
    return [{"id": f"task-{r['task_id']}", "module": "evidence", "title": r["title"],
             "detail": "Done, and the figure has not moved yet", "due": r["due"].isoformat(), "urgent": r["due"] < date.today(),
             "to": f"/data/evidence/tasks/{r['task_id']}"} for r in rows
            if state[r["id"]] == "awaiting_evidence"]


def conversations(actor: Actor, kpi: str, slice_: str | None) -> list[dict]:
    """For a watch: each task and each state it reaches is something new to say."""
    word = {"awaiting_evidence": "done, awaiting the figure", "verified": "verified", "in_progress": "started",
            "not_verified": "cancelled", "open": "raised", "done_override": "accepted with a reason"}
    return [{"id": f"{t['id']}:{t['state']}", "title": f"{t['title']}, {word.get(t['state'], t['state'])}",
             "link": f"/data/evidence/tasks/{t['id']}"} for t in tracked_tasks(actor, kpi, slice_)]


watches.register_source("tasks", conversations)
access.register_tracked("tasks", tracked_refs)
figures.register_around("tasks", around)
home.register_needs("tasks", needs)
register("tasks.brain", verify.keep_up)
