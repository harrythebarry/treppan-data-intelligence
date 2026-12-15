"""Dashboards from a prompt: create, revise by instruction, save, share as a template, export.

A dashboard is a specification, kept as immutable revisions. Each instruction is one model
call; the figures come from the compiler and are drawn again on the current load when read.
"""

import json
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, Query
from fastapi.responses import Response
from sqlalchemy import text

from app.ai import AzureModels
from app.api.conversations import Idempotency
from app.api.export_routes import submit_dashboard_export
from app.contracts import (
    DashboardCreate,
    DashboardEdit,
    DashboardExportCreate,
    DashboardFromTemplate,
    DashboardRevise,
    DashboardUpdate,
    Filters,
)
from app.dashboards import DashboardSpec, check_chart, check_tile, render, validate_spec
from app.db import all_rows, engine, one
from app.domain import TEMPLATE_CATEGORIES, model_for
from app.errors import ServiceError
from app.identity import current_user, personas
from app.jobs import require_publication, submit
from app.platform import results
from app.platform.access import owner, part
from app.platform.routes import declare

router = APIRouter(tags=["dashboards from a prompt"])
KINDS = "('dashboard','dashboard_revision')"


def page(filters):
    return filters.model_dump(mode="json", exclude_none=True) if filters else {}


def visible(dashboard_id):
    """A dashboard this person owns, or one anybody saved as a template."""
    row = one("SELECT * FROM app.dashboards WHERE id=:id AND (user_id=:u OR is_template)",
              {"id": dashboard_id, "u": current_user()})
    if not row:
        raise ServiceError("not_found", "Dashboard not found.", 404)
    return row


def owned(dashboard_id):
    row = visible(dashboard_id)
    if row["user_id"] != current_user():
        raise ServiceError("forbidden", "Only the owner can change this dashboard. Start a new "
                                        "dashboard from it instead.", 403)
    return row


def latest_revision(dashboard_id, connection=None):
    return one("""SELECT * FROM app.dashboard_revisions WHERE dashboard_id=:d
                  ORDER BY revision DESC LIMIT 1""", {"d": dashboard_id}, connection)


def revision_of(dashboard_id, revision_id):
    if not revision_id:
        return latest_revision(dashboard_id)
    row = one("SELECT * FROM app.dashboard_revisions WHERE dashboard_id=:d AND id=:id",
              {"d": dashboard_id, "id": revision_id})
    if not row:
        raise ServiceError("not_found", "Dashboard revision not found.", 404)
    return row


def check_template(template_id):
    """A model template id, or the UUID of a dashboard this person may start from."""
    if not template_id:
        return
    pub = require_publication()
    if model_for(pub["semantic_version"]).starting_spec(template_id) is not None:
        return
    try:
        identifier = UUID(template_id)
    except ValueError:
        raise ServiceError("not_found", "Unknown dashboard template.", 404)
    visible(identifier)
    if not latest_revision(identifier):
        raise ServiceError("not_found", "That dashboard has no revision to start from.", 404)


@router.post("/dashboards", status_code=202)
def create_dashboard(body: DashboardCreate, idempotency_key: Idempotency = None):
    AzureModels().require_chat()
    check_template(body.template_id)

    def initialize(conn):
        identifier = uuid4()
        conn.execute(
            text("""INSERT INTO app.dashboards(id,user_id,title,template_id)
                    VALUES(:id,:u,:t,:template)"""),
            {"id": identifier, "u": current_user(), "t": body.instruction[:100],
             "template": body.template_id})
        return {"dashboard_id": str(identifier)}

    return submit("dashboard", body.model_dump(mode="json"), idempotency_key, initialize)


@router.post("/dashboards/{dashboard_id}/revisions", status_code=202)
def revise_dashboard(dashboard_id: UUID, body: DashboardRevise,
                     idempotency_key: Idempotency = None):
    dashboard = owned(dashboard_id)
    AzureModels().require_chat()
    values = body.model_dump(mode="json")
    if body.filters is None:
        current = latest_revision(dashboard_id)
        values["filters"] = current["filters"] if current else {}

    def initialize(conn):
        conn.execute(text("SELECT pg_advisory_xact_lock(hashtext(:d))"),
                     {"d": str(dashboard_id)})
        if one(f"""SELECT id FROM ops.jobs WHERE kind IN {KINDS} AND payload->>'dashboard_id'=:d
                   AND status IN ('queued','running','retrying') LIMIT 1""",
               {"d": str(dashboard_id)}, conn):
            raise ServiceError("dashboard_busy", "The dashboard is still being prepared. "
                                                 "Wait for it to finish.", 409)
        return {}

    return submit("dashboard_revision",
                  dict(values, dashboard_id=str(dashboard_id),
                       template_id=dashboard["template_id"]),
                  idempotency_key, initialize)


def element_name(model, kind, element):
    if kind == "tile":
        return element.label or model.measures.get(element.measure, {}).get("label",
                                                                             element.measure)
    return element.title or ", ".join(model.measures.get(m, {}).get("label", m)
                                      for m in element.measures)


def edited(model, spec, body):
    """The specification with one element changed, and a line saying what changed."""
    ref, field = body.element, "tiles" if body.element.kind == "tile" else "charts"
    if ref.section >= len(spec.sections):
        raise ServiceError("not_found", "That section is not in this revision.", 404)
    section = spec.sections[ref.section]
    items = list(getattr(section, field))
    if ref.index >= len(items):
        raise ServiceError("not_found", f"That {ref.kind} is not in this revision.", 404)
    name = element_name(model, ref.kind, items[ref.index])
    if body.action == "update":
        element = body.tile if ref.kind == "tile" else body.chart
        if element is None:
            raise ServiceError("invalid_request", f"Send the changed {ref.kind}.", 422)
        reason = (check_tile if ref.kind == "tile" else check_chart)(model, element)
        if reason:
            raise ServiceError("invalid_element", f"This {ref.kind} cannot be drawn: {reason}",
                               422)
        items[ref.index] = element
        line = f"Edited the {ref.kind} “{element_name(model, ref.kind, element)}”"
    elif body.action == "remove":
        items.pop(ref.index)
        line = f"Removed the {ref.kind} “{name}”"
    else:
        other = ref.index + (-1 if body.action == "move_earlier" else 1)
        if not 0 <= other < len(items):
            raise ServiceError("invalid_request", f"The {ref.kind} cannot move further.", 422)
        items[ref.index], items[other] = items[other], items[ref.index]
        line = f"Moved the {ref.kind} “{name}” " + (
            "earlier" if body.action == "move_earlier" else "later")
    sections = list(spec.sections)
    sections[ref.section] = section.model_copy(update={field: items})
    sections = [s for s in sections if s.tiles or s.charts]
    if not sections:
        raise ServiceError("empty_dashboard", "A dashboard needs at least one figure. Delete "
                                              "the dashboard instead.", 422)
    return DashboardSpec.model_validate(dict(spec.model_dump(), sections=[
        s.model_dump() for s in sections])), line


@router.post("/dashboards/{dashboard_id}/edits", status_code=201)
def edit_dashboard(dashboard_id: UUID, body: DashboardEdit):
    """A direct change to one tile or chart: no model call, checked against the catalogue
    like a generated dashboard, and kept as a new revision."""
    owned(dashboard_id)
    pub = require_publication()
    model = model_for(pub["semantic_version"])
    with engine().begin() as conn:
        conn.execute(text("SELECT pg_advisory_xact_lock(hashtext(:d))"),
                     {"d": str(dashboard_id)})
        if one(f"""SELECT id FROM ops.jobs WHERE kind IN {KINDS} AND payload->>'dashboard_id'=:d
                   AND status IN ('queued','running','retrying') LIMIT 1""",
               {"d": str(dashboard_id)}, conn):
            raise ServiceError("dashboard_busy", "The dashboard is still being prepared. "
                                                 "Wait for it to finish.", 409)
        latest = latest_revision(dashboard_id, conn)
        if not latest:
            raise ServiceError("dashboard_not_ready", "The dashboard has no revision yet.", 409)
        if str(latest["id"]) != str(body.revision_id):
            raise ServiceError("revision_conflict", "The dashboard has a newer revision. "
                                                    "Reload it and make the change there.", 409)
        spec, line = edited(model, DashboardSpec.model_validate(latest["spec"]), body)
        revision_id = uuid4()
        conn.execute(
            text("""INSERT INTO app.dashboard_revisions
                    (id,dashboard_id,revision,publication_id,instruction,spec,notes,filters)
                    VALUES(:id,:d,:n,:p,:i,CAST(:s AS jsonb),CAST(:notes AS jsonb),
                           CAST(:f AS jsonb))"""),
            {"id": revision_id, "d": dashboard_id, "n": latest["revision"] + 1,
             "p": pub["id"], "i": line,
             "s": json.dumps(spec.model_dump(mode="json", exclude_none=True)),
             "notes": json.dumps(latest["notes"] or []),
             "f": json.dumps(latest["filters"] or {})})
        conn.execute(text("UPDATE app.dashboards SET updated_at=now() WHERE id=:id"),
                     {"id": dashboard_id})
    return {"revision_id": str(revision_id), "revision": latest["revision"] + 1,
            "instruction": line}


@router.get("/dashboards")
def list_dashboards():
    names = {pid: p["name"] for pid, p in personas().items()}
    rows = all_rows(
        """SELECT d.id,d.title,d.template_id,d.saved,d.is_template,d.created_at,d.updated_at,
                  d.user_id,(SELECT MAX(revision) FROM app.dashboard_revisions r
                             WHERE r.dashboard_id=d.id) AS revision
           FROM app.dashboards d WHERE d.user_id=:u OR d.is_template
           ORDER BY d.updated_at DESC LIMIT 200""", {"u": current_user()})
    return {"dashboards": [dict({k: v for k, v in r.items() if k != "user_id"},
                                owner_name=names.get(r["user_id"], r["user_id"]),
                                mine=r["user_id"] == current_user()) for r in rows]}


def size(spec):
    sections = (spec or {}).get("sections", [])
    return {"tiles": sum(len(s.get("tiles") or []) for s in sections),
            "charts": sum(len(s.get("charts") or []) for s in sections)}


@router.get("/dashboards/library")
def dashboard_library():
    """Everything a dashboard can start from: the standard views, the finance template
    library by category, and the templates people saved from their own prompts."""
    model = model_for(require_publication()["semantic_version"])
    templates = [dict(id=d["id"], title=d["title"], description=d.get("description"),
                      category="standard", audience=[], tags=[], source="standard", **size(d))
                 for d in model.dashboards.values()]
    templates += [dict(id=t["id"], title=t["title"], description=t.get("description"),
                       category=t["category"], audience=t.get("audience") or [],
                       tags=t.get("tags") or [], source="library", **size(t))
                  for t in model.templates.values()]
    labels = {"standard": "Standard views", **TEMPLATE_CATEGORIES}
    for template in templates:
        template["category_label"] = labels.get(template["category"], template["category"])
    categories = [{"id": key, "label": label,
                   "count": sum(t["category"] == key for t in templates)}
                  for key, label in labels.items()]
    names = {pid: p["name"] for pid, p in personas().items()}
    saved = all_rows(
        """SELECT d.id,d.title,d.user_id,d.created_at,d.updated_at,
                  (SELECT r.spec FROM app.dashboard_revisions r WHERE r.dashboard_id=d.id
                   ORDER BY r.revision DESC LIMIT 1) AS spec,
                  (SELECT r.instruction FROM app.dashboard_revisions r
                   WHERE r.dashboard_id=d.id ORDER BY r.revision LIMIT 1) AS instruction
           FROM app.dashboards d WHERE d.is_template ORDER BY d.updated_at DESC LIMIT 200""")
    return {"categories": [c for c in categories if c["count"]], "templates": templates,
            "saved": [dict(id=r["id"], title=r["title"], instruction=r["instruction"],
                           owner_name=names.get(r["user_id"], r["user_id"]),
                           mine=r["user_id"] == current_user(), created_at=r["created_at"],
                           updated_at=r["updated_at"], **size(r["spec"]))
                      for r in saved if r["spec"]]}


@router.post("/dashboards/from-template", status_code=201)
def dashboard_from_template(body: DashboardFromTemplate):
    """A dashboard drawn straight from a template, with no model call. It opens in the
    studio, where each figure can be edited and the whole changed by instruction."""
    pub = require_publication()
    model = model_for(pub["semantic_version"])
    spec = model.starting_spec(body.template_id)
    if spec is not None:
        name = spec["title"]
    else:
        try:
            source_id = UUID(body.template_id)
        except ValueError:
            raise ServiceError("not_found", "Unknown dashboard template.", 404)
        source = visible(source_id)
        latest = latest_revision(source_id)
        if not latest:
            raise ServiceError("not_found", "That dashboard has no revision to start from.", 404)
        spec, name = latest["spec"], source["title"]
    # A saved template may predate a catalogue change; what no longer draws is left out.
    clean, notes = validate_spec(model, DashboardSpec.model_validate(spec))
    dashboard_id, revision_id = uuid4(), uuid4()
    with engine().begin() as conn:
        conn.execute(
            text("""INSERT INTO app.dashboards(id,user_id,title,template_id)
                    VALUES(:id,:u,:t,:template)"""),
            {"id": dashboard_id, "u": current_user(), "t": (body.title or name)[:100],
             "template": body.template_id})
        conn.execute(
            text("""INSERT INTO app.dashboard_revisions
                    (id,dashboard_id,revision,publication_id,instruction,spec,notes,filters)
                    VALUES(:id,:d,1,:p,:i,CAST(:s AS jsonb),CAST(:notes AS jsonb),
                           CAST(:f AS jsonb))"""),
            {"id": revision_id, "d": dashboard_id, "p": pub["id"],
             "i": f"From the template “{name}”",
             "s": json.dumps(clean.model_dump(mode="json", exclude_none=True)),
             "notes": json.dumps(notes), "f": json.dumps(page(body.filters))})
    return {"dashboard_id": str(dashboard_id), "revision_id": str(revision_id)}


@router.get("/dashboards/{dashboard_id}")
def get_dashboard(dashboard_id: UUID):
    row = visible(dashboard_id)
    params = {"d": str(dashboard_id), "u": current_user()}
    turns = all_rows(
        f"""SELECT id AS job_id,payload->>'instruction' AS instruction,status,result,error,
                   created_at,computed_scope,computed_reads FROM ops.jobs
            WHERE kind IN {KINDS} AND payload->>'dashboard_id'=:d AND user_id=:u
            ORDER BY created_at,id""", params)
    turns = [results.cut_job(t) for t in turns]
    job = one(f"""SELECT id,kind,status,error FROM ops.jobs WHERE kind IN {KINDS}
                  AND payload->>'dashboard_id'=:d AND user_id=:u
                  ORDER BY created_at DESC,id DESC LIMIT 1""", params)
    names = {pid: p["name"] for pid, p in personas().items()}
    return {"id": row["id"], "title": row["title"], "template_id": row["template_id"],
            "saved": row["saved"], "is_template": row["is_template"],
            "owner_name": names.get(row["user_id"], row["user_id"]),
            "mine": row["user_id"] == current_user(), "created_at": row["created_at"],
            "updated_at": row["updated_at"], "turns": turns,
            "latest_revision": latest_revision(dashboard_id), "latest_job": job}


@router.get("/dashboards/{dashboard_id}/revisions")
def dashboard_revisions(dashboard_id: UUID):
    visible(dashboard_id)
    return {"revisions": all_rows(
        """SELECT id,revision,instruction,publication_id,created_at,notes
           FROM app.dashboard_revisions WHERE dashboard_id=:d ORDER BY revision""",
        {"d": dashboard_id})}


def rendered(dashboard_id, revision_id, filters):
    """The stored specification drawn on the current load. Page filters replace the filters
    the revision was built with when any is given."""
    revision = revision_of(dashboard_id, revision_id)
    if not revision:
        raise ServiceError("dashboard_not_ready", "The dashboard has no revision yet.", 409)
    pub = require_publication()
    spec = DashboardSpec.model_validate(revision["spec"])
    chosen = page(filters) if filters and page(filters) else revision["filters"]
    return pub, revision, render(pub, spec, chosen)


class RenderQuery(Filters):
    revision_id: UUID | None = None


@router.get("/dashboards/{dashboard_id}/render")
def render_dashboard(dashboard_id: UUID, query: Annotated[RenderQuery, Query()]):
    visible(dashboard_id)
    filters = Filters.model_validate(query.model_dump(exclude={"revision_id"}))
    _, revision, dashboard = rendered(dashboard_id, query.revision_id, filters)
    return {"dashboard": dict(dashboard, dashboard_id=str(dashboard_id)),
            "revision": {k: revision[k] for k in ("id", "revision", "instruction", "notes",
                                                  "filters", "created_at")}}


@router.patch("/dashboards/{dashboard_id}")
def update_dashboard(dashboard_id: UUID, body: DashboardUpdate):
    row = owned(dashboard_id)
    if body.is_template and not latest_revision(dashboard_id):
        raise ServiceError("dashboard_not_ready", "Only a built dashboard can be shared as a "
                                                  "template.", 409)
    with engine().begin() as conn:
        conn.execute(
            text("""UPDATE app.dashboards SET title=:t,saved=:s,is_template=:tpl,
                    updated_at=now() WHERE id=:id"""),
            {"id": dashboard_id, "t": body.title or row["title"],
             "s": row["saved"] if body.saved is None else body.saved,
             # A template is saved by definition.
             "tpl": row["is_template"] if body.is_template is None else body.is_template})
        if body.is_template:
            conn.execute(text("UPDATE app.dashboards SET saved=true WHERE id=:id"),
                         {"id": dashboard_id})
    return {"id": dashboard_id}


@router.delete("/dashboards/{dashboard_id}", status_code=204)
def delete_dashboard(dashboard_id: UUID):
    owned(dashboard_id)
    with engine().begin() as conn:
        conn.execute(text("SELECT pg_advisory_xact_lock(hashtext(:d))"),
                     {"d": str(dashboard_id)})
        if one(f"""SELECT id FROM ops.jobs WHERE kind IN {KINDS} AND payload->>'dashboard_id'=:d
                   AND status IN ('queued','running','retrying') LIMIT 1""",
               {"d": str(dashboard_id)}, conn):
            raise ServiceError("dashboard_busy", "Wait for the dashboard to finish before "
                                                 "deleting it.", 409)
        conn.execute(text("DELETE FROM app.dashboards WHERE id=:id"), {"id": dashboard_id})
    return Response(status_code=204)


@router.post("/dashboards/{dashboard_id}/exports", status_code=202)
def export_dashboard(dashboard_id: UUID, body: DashboardExportCreate,
                     idempotency_key: Idempotency = None):
    """The dashboard as drawn on the current load, captured once at submission."""
    visible(dashboard_id)
    if not revision_of(dashboard_id, body.revision_id):
        raise ServiceError("dashboard_not_ready", "The dashboard has no revision yet.", 409)

    def spec():
        _, revision, dashboard = rendered(dashboard_id, body.revision_id, body.filters)
        return dict(dashboard, notes=revision["notes"])

    return submit_dashboard_export(spec, body.format, idempotency_key,
                         {"dashboard_id": str(dashboard_id),
                          "revision_id": str(body.revision_id) if body.revision_id else None,
                          "filters": page(body.filters)})


# What each route needs (app/platform/access.py). A route missing here fails at import.
declare(router, {
    ("POST", "/dashboards"): part("boards"),
    ("POST", "/dashboards/{dashboard_id}/revisions"): part("boards"),
    ("POST", "/dashboards/{dashboard_id}/edits"): part("boards"),
    ("GET", "/dashboards"): part("boards"),
    ("GET", "/dashboards/library"): part("boards"),
    ("POST", "/dashboards/from-template"): part("boards"),
    ("GET", "/dashboards/{dashboard_id}"): part("boards"),
    ("GET", "/dashboards/{dashboard_id}/revisions"): part("boards"),
    ("GET", "/dashboards/{dashboard_id}/render"): part("boards"),
    ("POST", "/dashboards/{dashboard_id}/exports"): part("boards"),
    ("PATCH", "/dashboards/{dashboard_id}"): owner("dashboard"),
    ("DELETE", "/dashboards/{dashboard_id}"): owner("dashboard"),
})
