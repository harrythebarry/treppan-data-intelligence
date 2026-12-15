"""Exports reuse server evidence captured once; the browser cannot submit figures."""

from uuid import UUID, uuid4

from fastapi import APIRouter
from sqlalchemy import text

from app.analytics import standard_dashboard
from app.api.conversations import Idempotency
from app.contracts import ExportCreate, StandardExportCreate
from app.dashboards import anything_open, template
from app.db import json_param, one, publication
from app.domain import model_for
from app.errors import ServiceError
from app.identity import current_user
from app.jobs import require_publication, submit
from app.modules.figures.domains import at_level
from app.platform import results
from app.platform.access import signed_in
from app.platform.errors import DataError
from app.platform.routes import declare

router = APIRouter(tags=["exports"])


def published(identifier):
    row = publication(identifier)
    if not row:
        raise ServiceError("not_found", "The selected load was not found.", 404)
    return row


def submit_dashboard_export(spec, fmt, idempotency_key, extra=None):
    """Draw the dashboard once at submission; a retry or repeat reuses the same capture. It
    holds only what the person may export: a figure they may only view is drawn closed."""
    pub = require_publication()

    def initialize(conn):
        identifier = uuid4()
        with at_level("export"):
            drawn = spec()
        if not anything_open(drawn):
            raise DataError("out_of_scope", "Your role does not export these figures.")
        conn.execute(
            text("""INSERT INTO app.exports(id,user_id,dashboard_spec,computed_reads)
                    VALUES(:id,:u,CAST(:s AS jsonb),CAST(:r AS jsonb))"""),
            {"id": identifier, "u": current_user(), "s": json_param(drawn),
             "r": results.stamp_reads()})
        return {"export_id": str(identifier)}

    return submit("export", dict(extra or {}, format=fmt), idempotency_key, initialize,
                  pinned_pub=pub)


@router.post("/briefs/{brief_id}/exports", status_code=202)
def export_brief(brief_id: UUID, body: ExportCreate, idempotency_key: Idempotency = None):
    brief = one("SELECT * FROM app.briefs WHERE id=:id AND user_id=:u",
                {"id": brief_id, "u": current_user()})
    if not brief:
        raise ServiceError("not_found", "Saved brief not found.", 404)
    results.require_visible(brief, minimum="export")

    def initialize(conn):
        identifier = uuid4()
        conn.execute(text("""INSERT INTO app.exports(id,user_id,brief_id,computed_scope,
                                                     computed_reads)
                             SELECT :id,:u,id,computed_scope,computed_reads FROM app.briefs
                             WHERE id=:b"""),
                     {"id": identifier, "u": current_user(), "b": brief_id})
        return {"export_id": str(identifier)}

    return submit("export", {"brief_id": str(brief_id), "format": body.format},
                  idempotency_key, initialize, pinned_pub={"id": brief["publication_id"]})


@router.post("/dashboards/standard/{template_id}/exports", status_code=202)
def export_standard_dashboard(template_id: str, body: StandardExportCreate,
                              idempotency_key: Idempotency = None):
    """A standard view as drawn on the current load with these filters."""
    pub = require_publication()
    filters = body.filters.model_dump(mode="json", exclude_none=True)
    template(model_for(pub["semantic_version"]), template_id)  # an unknown template is a 404
    return submit_dashboard_export(
        lambda: standard_dashboard(require_publication(), template_id, filters),
        body.format, idempotency_key, {"template_id": template_id, "filters": filters})


# What each route needs (app/platform/access.py). A route missing here fails at import.
declare(router, {
    ("POST", "/briefs/{brief_id}/exports"): signed_in(),
    ("POST", "/dashboards/standard/{template_id}/exports"): signed_in(),
})
