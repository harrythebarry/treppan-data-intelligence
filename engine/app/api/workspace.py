"""My dashboard (pins and alerts), tasks tracked to a KPI, and rooms."""

from datetime import date
from decimal import Decimal
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Query
from pydantic import Field
from sqlalchemy import text

from app import analytics
from app.contracts import Filters, StrictModel
from app.db import all_rows, engine, json_param, one, previous_publication, publication
from app.domain import model_for
from app.errors import ServiceError
from app.identity import access, current_user, person, personas
from app.jobs import require_publication
from app.platform import results
from app.platform.access import owner, part, signed_in
from app.platform.routes import declare
from app.semantic_model import measure_states
from app.tasks_service import (
    STATES,
    close,
    figure_level,
    freeze_request,
    log,
    met,
    moved,
    person_names,
    read_value,
    refresh_tasks,
    state_of,
    suggest_people,
)

router = APIRouter()


def page(filters):
    return filters.model_dump(mode="json", exclude_none=True)


def sees_everything():
    me = person()
    return me["businesses"] is None and me["projects"] is None


def text_number(value):
    """Decimals travel as strings; FastAPI would turn them into floats."""
    return None if value is None else str(value)


# ---------------------------------------------------------------- pins and alerts

class Alert(StrictModel):
    op: Literal["above", "below", "change_pct"]
    threshold: float


class PinCreate(StrictModel):
    title: str = Field(min_length=1, max_length=120)
    kind: Literal["tile", "chart"]
    element: dict
    filters: Filters = Field(default_factory=Filters)
    page: str = Field("My dashboard", min_length=1, max_length=60)
    source: dict = Field(default_factory=dict)
    alert: Alert | None = None


class PinUpdate(StrictModel):
    title: str | None = Field(None, min_length=1, max_length=120)
    page: str | None = Field(None, min_length=1, max_length=60)
    position: int | None = Field(None, ge=0)
    alert: Alert | None = None
    clear_alert: bool = False


def alert_state(pub, pin, card):
    alert = pin["alert"]
    if not alert or pin["kind"] != "tile" or card.get("value") is None:
        return None
    value, threshold = Decimal(str(card["value"])), Decimal(str(alert["threshold"]))
    if alert["op"] in ("above", "below"):
        triggered = value > threshold if alert["op"] == "above" else value < threshold
        return {"triggered": triggered, "op": alert["op"], "threshold": alert["threshold"],
                "value": card["value"],
                "message": f"{pin['title']} is {alert['op']} the threshold."}
    earlier = previous_publication(pub)
    if not earlier:
        return {"triggered": False, "op": alert["op"], "threshold": alert["threshold"],
                "value": card["value"], "message": "No earlier load to compare with."}
    before = analytics.render_element(earlier, "tile", pin["element"], pin["filters"])["value"]
    if before in (None, 0) or Decimal(str(before)) == 0:
        return None
    change = (value - Decimal(str(before))) / abs(Decimal(str(before))) * 100
    return {"triggered": abs(change) >= threshold, "op": alert["op"],
            "threshold": alert["threshold"], "value": card["value"], "previous": before,
            "change_pct": float(round(change, 1)),
            "message": f"{pin['title']} changed by {round(change, 1)}% since the load of "
                       f"{earlier['as_of']:%-d %b}."}


def rendered_pins(pub, page_name=None):
    rows = all_rows(
        """SELECT * FROM app.pins WHERE user_id=:u AND (CAST(:p AS text) IS NULL OR page=:p)
           ORDER BY page, position, created_at""", {"u": current_user(), "p": page_name})
    result = []
    for pin in rows:
        item = dict(pin)
        try:
            item["rendered"] = analytics.render_element(pub, pin["kind"], pin["element"],
                                                        pin["filters"])
            item["alert_state"] = alert_state(pub, pin, item["rendered"])
            item["error"] = None
        except ServiceError as error:
            item.update(rendered=None, alert_state=None, error=error.message)
        result.append(item)
    return result


@router.get("/pins", tags=["my dashboard"])
def list_pins(page_name: str | None = Query(None, alias="page", max_length=60)):
    pub = require_publication()
    pins = rendered_pins(pub, page_name)
    pages = [r["page"] for r in all_rows(
        "SELECT page FROM app.pins WHERE user_id=:u GROUP BY page ORDER BY MIN(created_at)",
        {"u": current_user()})]
    return {"pages": pages or ["My dashboard"], "pins": pins,
            "provenance": analytics.provenance(pub)}


@router.post("/pins", status_code=201, tags=["my dashboard"])
def create_pin(body: PinCreate):
    pub = require_publication()
    if body.alert and body.kind != "tile":
        raise ServiceError("invalid_request", "An alert can be set on a single figure only.", 422)
    analytics.render_element(pub, body.kind, body.element, page(body.filters))  # must be drawable
    with engine().begin() as conn:
        position = conn.execute(
            text("SELECT COALESCE(MAX(position),-1)+1 FROM app.pins WHERE user_id=:u AND page=:p"),
            {"u": current_user(), "p": body.page}).scalar_one()
        pin_id = conn.execute(
            text("""INSERT INTO app.pins(user_id,page,title,kind,element,filters,source,position,alert)
                VALUES(:u,:p,:t,:k,CAST(:e AS jsonb),CAST(:f AS jsonb),CAST(:s AS jsonb),:pos,
                       CAST(:a AS jsonb)) RETURNING id"""),
            {"u": current_user(), "p": body.page, "t": body.title, "k": body.kind,
             "e": json_param(body.element), "f": json_param(page(body.filters)),
             "s": json_param(body.source), "pos": position,
             "a": json_param(body.alert.model_dump()) if body.alert else None}).scalar_one()
    return {"id": pin_id}


@router.patch("/pins/{pin_id}", tags=["my dashboard"])
def update_pin(pin_id: UUID, body: PinUpdate):
    pin = one("SELECT * FROM app.pins WHERE id=:id AND user_id=:u",
              {"id": pin_id, "u": current_user()})
    if not pin:
        raise ServiceError("not_found", "Pin not found.", 404)
    if body.alert and pin["kind"] != "tile":
        raise ServiceError("invalid_request", "An alert can be set on a single figure only.", 422)
    alert = None if body.clear_alert else (body.alert.model_dump() if body.alert else pin["alert"])
    destination = body.page or pin["page"]
    position = pin["position"] if body.position is None else body.position
    with engine().begin() as conn:
        if body.position is None and destination != pin["page"]:
            # A pin moved to another page goes to its end, not to the place it held on the old one.
            position = conn.execute(
                text("""SELECT COALESCE(MAX(position),-1)+1 FROM app.pins
                        WHERE user_id=:u AND page=:p AND id<>:id"""),
                {"u": current_user(), "p": destination, "id": pin_id}).scalar_one()
        conn.execute(
            text("""UPDATE app.pins SET title=:t,page=:p,position=:pos,alert=CAST(:a AS jsonb)
                    WHERE id=:id"""),
            {"t": body.title or pin["title"], "p": destination, "pos": position,
             "a": json_param(alert) if alert else None, "id": pin_id})
    return {"id": pin_id}


@router.delete("/pins/{pin_id}", status_code=204, tags=["my dashboard"])
def delete_pin(pin_id: UUID):
    with engine().begin() as conn:
        conn.execute(text("DELETE FROM app.pins WHERE id=:id AND user_id=:u"),
                     {"id": pin_id, "u": current_user()})


def attention(pub, refresh=True):
    """Fired thresholds and tasks waiting on a figure, for the current person. Shared with
    the brief, which may run on a load that is no longer the active one (refresh=False)."""
    fired = [{"pin_id": p["id"], "title": p["title"], "page": p["page"], **p["alert_state"],
              "unit": (p["rendered"] or {}).get("unit"),
              "format": (p["rendered"] or {}).get("format")}
             for p in rendered_pins(pub) if p["alert_state"] and p["alert_state"]["triggered"]]
    if refresh:
        refresh_tasks(pub)
    tasks = [t for t in visible_tasks() if t["state"] in ("awaiting_figure", "figure_moved")]
    return {"as_of": str(pub["as_of"]), "alerts": fired, "tasks": tasks}


@router.get("/alerts", tags=["my dashboard"])
def alerts():
    """What needs this person's attention: fired thresholds and tasks waiting on a figure."""
    return attention(require_publication())


# ---------------------------------------------------------------- tasks

class TaskCreate(StrictModel):
    title: str = Field(min_length=1, max_length=160)
    note: str = Field("", max_length=2000)
    measure: str = Field(min_length=1, max_length=60)
    filters: dict[str, str | list[str]] = Field(default_factory=dict)
    page_filters: Filters = Field(default_factory=Filters)
    period: str | None = None
    target_op: Literal["gte", "lte"]
    target_value: float
    owner_id: str = Field(min_length=1, max_length=60)
    watchers: list[str] = Field(default_factory=list, max_length=8)
    due_date: date | None = None
    source: dict = Field(default_factory=dict)
    room_id: UUID | None = None


class TaskUpdate(StrictModel):
    work_status: Literal["open", "in_progress", "done", "cancelled"] | None = None
    owner_id: str | None = Field(None, max_length=60)
    watchers: list[str] | None = Field(None, max_length=8)
    due_date: date | None = None
    note: str | None = Field(None, max_length=2000)
    cancel_reason: str | None = Field(None, max_length=500)


class TaskSuggest(StrictModel):
    measure: str = Field(min_length=1, max_length=60)
    filters: dict[str, str | list[str]] = Field(default_factory=dict)
    page_filters: Filters = Field(default_factory=Filters)
    period: str | None = None


def present_task(task, names, measures):
    measure = measures.get(task["measure_id"], {})
    item = dict(task)
    item["state"] = state_of(task)
    item["state_label"] = STATES[item["state"]]
    item["owner_name"] = names.get(task["owner_id"], task["owner_id"])
    item["created_by_name"] = names.get(task["created_by"], task["created_by"])
    item["watcher_names"] = [names.get(w, w) for w in task["watchers"]]
    item["measure_label"] = measure.get("label", task["measure_id"])
    item["unit"] = measure.get("unit", "AED")
    item["good"] = measure.get("good", "up")
    baseline, target, current = (task["baseline_value"], task["target_value"],
                                 task["current_value"])
    progress = None
    if baseline is not None and current is not None:
        progress = 0.0 if target == baseline else float(
            max(0, min(1, (current - baseline) / (target - baseline))))
    item["progress"] = 1.0 if task["target_met"] else progress
    for key in ("baseline_value", "target_value", "current_value"):
        item[key] = text_number(task[key])
    return item


def visible_tasks(room_id=None):
    user = current_user()
    rows = all_rows(
        """SELECT * FROM app.tasks WHERE (CAST(:r AS uuid) IS NULL OR room_id=:r)
           ORDER BY created_at DESC""", {"r": room_id})
    def mine(task):
        return user in (task["created_by"], task["owner_id"], *task["watchers"])

    if not sees_everything() and room_id is None:
        rows = [t for t in rows if mine(t)]
    pub = publication()
    measures = model_for(pub["semantic_version"]).measures if pub else {}
    names = person_names()
    shown = []
    for task in rows:
        level = figure_level(task, pub) if pub else None
        if level is None and room_id is None and not mine(task):
            continue  # somebody else's task on a figure this person may not see
        shown.append(cut_task(present_task(task, names, measures), level))
    return shown


def cut_task(task, level):
    """A task whose figure is outside the person's access keeps its words and loses its numbers."""
    if level is None:
        task.update(baseline_value=None, current_value=None, target_value=None, progress=None,
                    closed=True)
    return dict(task, figure_level=level)


@router.post("/tasks/suggest", tags=["tasks"])
def suggest_task(body: TaskSuggest):
    """Pre-fill a task: the figure now, a target, and who should own and watch it."""
    pub = require_publication()
    model = model_for(pub["semantic_version"])
    if body.measure not in model.measures:
        raise ServiceError("invalid_request", "That figure is not in the KPI catalogue.", 422)
    measure = model.measures[body.measure]
    request = freeze_request(pub, body.measure, body.filters, page(body.page_filters), body.period,
                             access())
    value, _ = read_value(pub, request)
    good = measure.get("good", "up")
    target = None
    if value is not None:
        number = Decimal(str(value))
        if measure.get("unit") == "%":
            target = float(min(Decimal(100), number + 10) if good != "down" else max(Decimal(0), number - 10))
        else:
            target = float(round(number * (Decimal("1.1") if good != "down" else Decimal("0.8")), 0))
    people = suggest_people(pub, body.measure, body.filters, page(body.page_filters))
    return {
        "measure": {"id": body.measure, "label": measure["label"],
                    "unit": measure.get("unit", "AED"), "good": good,
                    "definition": measure["definition"],
                    "signoff": measure_states(pub)[body.measure]},
        "request": request, "value": value, "as_of": str(pub["as_of"]),
        "target_op": "lte" if good == "down" else "gte", "target_value": target, **people,
    }


@router.post("/tasks", status_code=201, tags=["tasks"])
def create_task(body: TaskCreate):
    pub = require_publication()
    model = model_for(pub["semantic_version"])
    if body.measure not in model.measures:
        raise ServiceError("invalid_request", "That figure is not in the KPI catalogue.", 422)
    names = person_names()
    for who in [body.owner_id, *body.watchers]:
        if who not in names:
            raise ServiceError("invalid_request", "Unknown owner or watcher.", 422)
    if body.room_id:
        room_for(body.room_id)  # a task joins a room only through one of its members
    request = freeze_request(pub, body.measure, body.filters, page(body.page_filters), body.period,
                             access())
    value, dataset = read_value(pub, request)
    probe = {"target_op": body.target_op, "target_value": body.target_value}
    with engine().begin() as conn:
        task_id = conn.execute(
            text("""INSERT INTO app.tasks(created_by,title,note,measure_id,request,baseline_value,
                baseline_publication_id,baseline_as_of,target_op,target_value,current_value,
                current_as_of,owner_id,watchers,due_date,target_met,source,room_id)
                VALUES(:u,:title,:note,:m,CAST(:r AS jsonb),:v,:p,:a,:op,:t,:v,:a,:o,
                       CAST(:w AS jsonb),:d,:met,CAST(:s AS jsonb),:room) RETURNING id"""),
            {"u": current_user(), "title": body.title, "note": body.note, "m": body.measure,
             "r": json_param(request), "v": value, "p": pub["id"], "a": pub["as_of"],
             "op": body.target_op, "t": body.target_value, "o": body.owner_id,
             "w": json_param(body.watchers), "d": body.due_date, "met": met(probe, value),
             "s": json_param(dict(body.source, query_id=dataset["query_id"])),
             "room": body.room_id}).scalar_one()
        log(conn, task_id, current_user(), "raised",
            {"value": str(value), "as_of": str(pub["as_of"]), "owner": body.owner_id})
    return {"id": task_id}


@router.get("/tasks", tags=["tasks"])
def list_tasks():
    pub = require_publication()
    refresh_tasks(pub)
    return {"as_of": str(pub["as_of"]), "states": STATES, "tasks": visible_tasks()}


@router.get("/tasks/{task_id}", tags=["tasks"])
def get_task(task_id: UUID):
    pub = require_publication()
    refresh_tasks(pub)
    task = next((t for t in visible_tasks() if t["id"] == task_id), None)
    if not task:
        raise ServiceError("not_found", "Task not found.", 404)
    names = person_names()
    events = [dict(e, actor_name=names.get(e["actor"], "System" if e["actor"] == "system"
                                             else e["actor"]))
              for e in all_rows("SELECT * FROM app.task_events WHERE task_id=:t ORDER BY id",
                                {"t": task_id})]
    if task["figure_level"] is None:
        for event in events:
            event["detail"] = {k: v for k, v in (event["detail"] or {}).items() if k != "value"}
    history = []
    from app.db import publications

    for load in publications():
        # Tracked opens the value when raised and the value now, not the loads between.
        if load["as_of"] < task["baseline_as_of"] or task["figure_level"] != "view":
            continue
        value, _ = read_value(load, task["request"])
        history.append({"as_of": str(load["as_of"]), "label": load["label"], "value": value})
    return dict(task, events=events, history=history)


@router.patch("/tasks/{task_id}", tags=["tasks"])
def update_task(task_id: UUID, body: TaskUpdate):
    pub = require_publication()
    task = one("SELECT * FROM app.tasks WHERE id=:id", {"id": task_id})
    if not task:
        raise ServiceError("not_found", "Task not found.", 404)
    if task["closed_at"] or task["work_status"] == "cancelled":
        raise ServiceError("task_final", "This task is closed or cancelled.", 409)
    user = current_user()
    if not sees_everything() and user not in (task["created_by"], task["owner_id"]):
        raise ServiceError("forbidden", "Only the owner or the person who raised it can change a task.", 403)
    if body.work_status == "cancelled" and not (body.cancel_reason or "").strip():
        raise ServiceError("reason_required", "A task can be cancelled only with a reason.", 422)
    names = person_names()
    for who in [body.owner_id, *(body.watchers or [])]:
        if who and who not in names:
            raise ServiceError("invalid_request", "Unknown owner or watcher.", 422)
    status = body.work_status or task["work_status"]
    with engine().begin() as conn:
        conn.execute(
            text("""UPDATE app.tasks SET work_status=:s,owner_id=:o,watchers=CAST(:w AS jsonb),
                due_date=:d,note=:n,cancel_reason=:c,updated_at=now() WHERE id=:id"""),
            {"s": status, "o": body.owner_id or task["owner_id"],
             "w": json_param(task["watchers"] if body.watchers is None else body.watchers),
             "d": body.due_date or task["due_date"],
             "n": task["note"] if body.note is None else body.note,
             "c": body.cancel_reason if status == "cancelled" else None, "id": task_id})
        if body.work_status and body.work_status != task["work_status"]:
            log(conn, task_id, user, "status_" + body.work_status,
                {"reason": body.cancel_reason} if body.cancel_reason else {})
        if body.owner_id and body.owner_id != task["owner_id"]:
            log(conn, task_id, user, "reassigned", {"owner": body.owner_id})
        # Done is the owner's statement. Closed needs the figure to have moved on a later load.
        if status == "done" and moved(task):
            close(conn, task_id, pub, task["current_value"])
    return {"id": task_id}


# ---------------------------------------------------------------- rooms

class RoomCreate(StrictModel):
    title: str = Field(min_length=1, max_length=160)
    kind: Literal["tile", "chart"]
    element: dict
    filters: Filters = Field(default_factory=Filters)
    members: list[str] = Field(default_factory=list, max_length=12)


class Evidence(StrictModel):
    title: str = Field(min_length=1, max_length=200)
    summary: str = Field("", max_length=1000)
    query_id: UUID | None = None
    value: str | None = Field(None, max_length=80)
    unit: str | None = Field(None, max_length=20)
    drill: dict | None = None
    message_id: UUID | None = None


class RoomMessage(StrictModel):
    kind: Literal["comment", "evidence", "decision"] = "comment"
    body: str = Field(min_length=1, max_length=4000)
    evidence: Evidence | None = None
    anchor: dict | None = None
    task_id: UUID | None = None


class RoomMembers(StrictModel):
    members: list[str] = Field(min_length=1, max_length=12)


def room_for(room_id):
    room = one(
        """SELECT r.* FROM app.rooms r JOIN app.room_members m ON m.room_id=r.id
           WHERE r.id=:id AND m.user_id=:u""", {"id": room_id, "u": current_user()})
    if not room:
        raise ServiceError("not_found", "Room not found, or you are not a member.", 404)
    return room


def room_messages(room_id, after=0):
    names = person_names()
    return [dict(m, author_name=names.get(m["author_id"], m["author_id"]),
                 evidence=cut_evidence(m["evidence"], m["author_id"]))
            for m in all_rows(
                "SELECT * FROM app.room_messages WHERE room_id=:r AND id>:a ORDER BY id",
                {"r": room_id, "a": after})]


def cut_evidence(evidence, author_id):
    """A figure a member attached, as another member may see it: without its value and summary
    when the query behind it read what they may not. Evidence that names no query says nothing
    of what it holds, so it opens only for somebody who sees every domain."""
    if not evidence or author_id == current_user():
        return evidence
    query = one("SELECT computed_scope,computed_reads FROM ops.queries WHERE id=:id",
                {"id": evidence["query_id"]}) if evidence.get("query_id") else None
    if results.row_visible(query or {}):
        return evidence
    return dict(evidence, value=None, summary="", closed=True)


@router.get("/rooms", tags=["rooms"])
def list_rooms():
    names = person_names()
    rows = all_rows(
        """SELECT r.id,r.title,r.created_by,r.created_at,r.element,
                  (SELECT COUNT(*) FROM app.room_messages m WHERE m.room_id=r.id) AS messages,
                  (SELECT MAX(created_at) FROM app.room_messages m WHERE m.room_id=r.id) AS last_message_at,
                  (SELECT jsonb_agg(user_id ORDER BY user_id) FROM app.room_members m WHERE m.room_id=r.id) AS members
           FROM app.rooms r JOIN app.room_members me ON me.room_id=r.id AND me.user_id=:u
           ORDER BY COALESCE((SELECT MAX(created_at) FROM app.room_messages m WHERE m.room_id=r.id),
                             r.created_at) DESC""", {"u": current_user()})
    return {"rooms": [dict(r, created_by_name=names.get(r["created_by"], r["created_by"]),
                           member_names=[names.get(m, m) for m in r["members"] or []])
                      for r in rows]}


@router.post("/rooms", status_code=201, tags=["rooms"])
def create_room(body: RoomCreate):
    pub = require_publication()
    analytics.render_element(pub, body.kind, body.element, page(body.filters))
    known = personas()
    members = {current_user(), *body.members}
    if not members <= set(known):
        raise ServiceError("invalid_request", "Unknown room member.", 422)
    with engine().begin() as conn:
        room_id = conn.execute(
            text("""INSERT INTO app.rooms(title,created_by,element,filters,publication_id)
                VALUES(:t,:u,CAST(:e AS jsonb),CAST(:f AS jsonb),:p) RETURNING id"""),
            {"t": body.title, "u": current_user(),
             "e": json_param({"kind": body.kind, "spec": body.element}),
             "f": json_param(page(body.filters)), "p": pub["id"]}).scalar_one()
        for member in sorted(members):
            conn.execute(text("INSERT INTO app.room_members(room_id,user_id) VALUES(:r,:u)"),
                         {"r": room_id, "u": member})
    return {"id": room_id}


@router.get("/rooms/{room_id}", tags=["rooms"])
def get_room(room_id: UUID, load: Literal["opened", "latest"] = "opened"):
    room = room_for(room_id)
    active = require_publication()
    opened = publication(room["publication_id"]) or active
    # Republished definitions on the same load are still that load: show the current ones.
    pub = active if load == "latest" or opened["batch_id"] == active["batch_id"] else opened
    names = person_names()
    element = room["element"]
    members = [r["user_id"] for r in all_rows(
        "SELECT user_id FROM app.room_members WHERE room_id=:r ORDER BY user_id", {"r": room_id})]
    try:
        rendered = analytics.render_element(pub, element["kind"], element["spec"], room["filters"])
        error = None
    except ServiceError as problem:
        rendered, error = None, problem.message
    side = one(
        "SELECT id FROM app.conversations WHERE room_id=:r AND user_id=:u ORDER BY created_at LIMIT 1",
        {"r": room_id, "u": current_user()})
    refresh_tasks(active)
    return {
        "id": room["id"], "title": room["title"], "created_by": room["created_by"],
        "created_by_name": names.get(room["created_by"], room["created_by"]),
        "created_at": room["created_at"], "kind": element["kind"], "element": element["spec"],
        "filters": room["filters"], "rendered": rendered, "error": error,
        "load": {"publication_id": str(pub["id"]), "as_of": str(pub["as_of"]),
                 "label": pub["label"], "is_latest": pub["as_of"] >= active["as_of"],
                 "latest_as_of": str(active["as_of"])},
        "members": [{"id": m, "name": names.get(m, m), "title": personas().get(m, {}).get("title")}
                    for m in members],
        "messages": room_messages(room_id), "tasks": visible_tasks(room_id),
        "side_conversation_id": side["id"] if side else None,
    }


@router.get("/rooms/{room_id}/messages", tags=["rooms"])
def poll_room(room_id: UUID, after: int = Query(0, ge=0)):
    room_for(room_id)
    return {"messages": room_messages(room_id, after)}


@router.post("/rooms/{room_id}/messages", status_code=201, tags=["rooms"])
def post_room_message(room_id: UUID, body: RoomMessage):
    room_for(room_id)
    kind = body.kind
    if body.evidence and kind == "comment":
        kind = "evidence"
    if kind == "evidence" and not body.evidence:
        raise ServiceError("evidence_required", "Evidence needs a figure or a query behind it.", 422)
    with engine().begin() as conn:
        if kind == "decision":
            backed = conn.execute(
                text("SELECT 1 FROM app.room_messages WHERE room_id=:r AND evidence IS NOT NULL LIMIT 1"),
                {"r": room_id}).first()
            if not backed and not body.evidence:
                raise ServiceError(
                    "evidence_required",
                    "A decision can be recorded once the room holds at least one piece of evidence.",
                    422)
        number = None
        if body.evidence:
            number = conn.execute(
                text("SELECT COALESCE(MAX(pin_number),0)+1 FROM app.room_messages WHERE room_id=:r"),
                {"r": room_id}).scalar_one()
        message_id = conn.execute(
            text("""INSERT INTO app.room_messages(room_id,author_id,kind,body,evidence,anchor,
                    pin_number,task_id)
                VALUES(:r,:u,:k,:b,CAST(:e AS jsonb),CAST(:a AS jsonb),:n,:t) RETURNING id"""),
            {"r": room_id, "u": current_user(), "k": kind, "b": body.body,
             "e": json_param(body.evidence.model_dump(mode="json")) if body.evidence else None,
             "a": json_param(body.anchor) if body.anchor else None, "n": number,
             "t": body.task_id}).scalar_one()
    return {"id": message_id, "pin_number": number, "kind": kind}


@router.post("/rooms/{room_id}/members", tags=["rooms"])
def add_room_members(room_id: UUID, body: RoomMembers):
    room_for(room_id)
    if not set(body.members) <= set(personas()):
        raise ServiceError("invalid_request", "Unknown room member.", 422)
    with engine().begin() as conn:
        for member in body.members:
            conn.execute(
                text("""INSERT INTO app.room_members(room_id,user_id) VALUES(:r,:u)
                        ON CONFLICT DO NOTHING"""), {"r": room_id, "u": member})
    return {"id": room_id}


@router.post("/rooms/{room_id}/side-conversation", tags=["rooms"])
def side_conversation(room_id: UUID):
    """This person's private Ask conversation for the room. Created on first use."""
    room = room_for(room_id)
    existing = one(
        "SELECT id FROM app.conversations WHERE room_id=:r AND user_id=:u ORDER BY created_at LIMIT 1",
        {"r": room_id, "u": current_user()})
    if existing:
        return {"conversation_id": existing["id"], "filters": room["filters"]}
    with engine().begin() as conn:
        conversation_id = conn.execute(
            text("""INSERT INTO app.conversations(user_id,assistant_type,title,room_id)
                VALUES(:u,'analytics',:t,:r) RETURNING id"""),
            {"u": current_user(), "t": "Side panel: " + room["title"][:150], "r": room_id}
        ).scalar_one()
    return {"conversation_id": conversation_id, "filters": room["filters"]}


# What each route needs (app/platform/access.py). A route missing here fails at import.
declare(router, {
    ("GET", "/pins"): part("boards"),
    ("POST", "/pins"): part("boards"),
    ("PATCH", "/pins/{pin_id}"): owner("pin"),
    ("DELETE", "/pins/{pin_id}"): owner("pin"),
    ("GET", "/alerts"): signed_in(),
    ("POST", "/tasks/suggest"): signed_in(),
    ("POST", "/tasks"): signed_in(),
    ("GET", "/tasks"): signed_in(),
    ("GET", "/tasks/{task_id}"): signed_in(),
    ("PATCH", "/tasks/{task_id}"): owner("task"),
    ("GET", "/rooms"): part("rooms"),
    ("POST", "/rooms"): part("rooms"),
    ("GET", "/rooms/{room_id}"): part("rooms"),
    ("GET", "/rooms/{room_id}/messages"): part("rooms"),
    ("POST", "/rooms/{room_id}/messages"): part("rooms"),
    ("POST", "/rooms/{room_id}/members"): part("rooms"),
    ("POST", "/rooms/{room_id}/side-conversation"): part("rooms"),
})
