"""My dashboard: pins and alerts. Tasks and rooms are the product API's (app/modules/tasks, app/modules/rooms)."""

from decimal import Decimal
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Query
from pydantic import Field
from sqlalchemy import text

from app import analytics
from app.contracts import Filters, StrictModel
from app.db import all_rows, engine, json_param, one, previous_publication
from app.domain import model_for
from app.errors import ServiceError
from app.identity import current_user, person
from app.jobs import require_publication
from app.platform.access import owner, part, signed_in
from app.platform.actor import current_actor
from app.platform.routes import declare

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


def waiting_tasks(pub):
    """The person's tasks that are done in Brain while their figure has not followed, as the finance pages show a task.
    A task of theirs on a figure outside their access keeps its words and has no numbers."""
    from app.modules.evidence.checking import name_of
    from app.modules.tasks import service as tasks

    measures = model_for(pub["semantic_version"]).measures
    shown = []
    for task in tasks.tracked_tasks(current_actor(), open_=True):
        if task["state"] != "awaiting_evidence":
            continue
        measure = measures.get(task["kpi"], {})
        shown.append({
            "id": task["id"], "title": task["title"], "measure_id": task["kpi"],
            "measure_label": measure.get("label", task["kpi"]), "unit": measure.get("unit", "AED"),
            "good": measure.get("good", "up"), "slice": task["slice"], "link": f"/data/evidence/tasks/{task['id']}",
            "target_op": "gte" if task["direction"] == "min" else "lte",
            "baseline_value": text_number(task.get("atRaise")), "target_value": text_number(task.get("target")),
            "current_value": text_number(task.get("now")), "owner_id": task["owner"],
            "owner_name": name_of(task["owner"]) or task["owner"], "due_date": task["due"],
            "work_status": "done", "state": "awaiting_figure", "state_label": "Waiting for its figure"})
    return shown


def attention(pub, refresh=True):
    """Fired thresholds and tasks waiting on a figure, for the current person. Shared with the brief, which may run on
    a load that is no longer the active one (refresh=False): a task stands on the active load, so it is then left out."""
    fired = [{"pin_id": p["id"], "title": p["title"], "page": p["page"], **p["alert_state"],
              "unit": (p["rendered"] or {}).get("unit"),
              "format": (p["rendered"] or {}).get("format")}
             for p in rendered_pins(pub) if p["alert_state"] and p["alert_state"]["triggered"]]
    return {"as_of": str(pub["as_of"]), "alerts": fired, "tasks": waiting_tasks(pub) if refresh else []}


@router.get("/alerts", tags=["my dashboard"])
def alerts():
    """What needs this person's attention: fired thresholds and tasks waiting on a figure."""
    return attention(require_publication())


# What each route needs (app/platform/access.py). A route missing here fails at import.
declare(router, {
    ("GET", "/pins"): part("boards"),
    ("POST", "/pins"): part("boards"),
    ("PATCH", "/pins/{pin_id}"): owner("pin"),
    ("DELETE", "/pins/{pin_id}"): owner("pin"),
    ("GET", "/alerts"): signed_in(),
})
