from uuid import UUID, uuid4

from fastapi import APIRouter
from fastapi.responses import FileResponse
from sqlalchemy import text

from app.ai import AzureModels
from app.api.conversations import Idempotency
from app.config import settings
from app.contracts import ReportCreate, ReportExportCreate
from app.db import all_rows, one
from app.errors import ServiceError
from app.identity import current_user, person
from app.jobs import submit
from app.platform import results
from app.platform.access import signed_in
from app.platform.routes import declare
from app.workflows import REPORT_TEMPLATES

router = APIRouter(tags=["reports"])
CONTENT_TYPES = {
    "pdf": "application/pdf",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
}


def own_report(identifier):
    row = one(
        "SELECT * FROM app.reports WHERE id=:id AND user_id=:u", {"id": identifier, "u": current_user()}
    )
    if not row:
        raise ServiceError("not_found", "Report not found.", 404)
    return row


def latest_revision(report_id):
    return one(
        "SELECT * FROM app.report_revisions WHERE report_id=:id ORDER BY revision DESC LIMIT 1",
        {"id": report_id},
    )


@router.get("/report-templates")
def templates():
    return {
        "templates": REPORT_TEMPLATES,
        "composable_new_reports": True,
        "maximum_queries": 4,
        "maximum_charts": 6,
    }


@router.post("/reports", status_code=202)
def create_report(body: ReportCreate, idempotency_key: Idempotency = None):
    AzureModels().require_chat()

    def initialize(conn):
        identifier = uuid4()
        conn.execute(
            text("INSERT INTO app.reports(id,user_id,title) VALUES(:id,:u,:t)"),
            {"id": identifier, "u": current_user(), "t": body.question[:200]},
        )
        return {"report_id": str(identifier)}

    return submit("report", body.model_dump(mode="json"), idempotency_key, initialize)


@router.get("/reports")
def reports():
    return {
        "reports": all_rows(
            """SELECT r.*,rr.id AS latest_revision_id,rr.revision FROM app.reports r
        LEFT JOIN LATERAL (SELECT id,revision FROM app.report_revisions WHERE report_id=r.id ORDER BY revision DESC LIMIT 1) rr ON true
        WHERE r.user_id=:u ORDER BY r.created_at DESC LIMIT 100""",
            {"u": current_user()},
        )
    }


@router.get("/reports/{report_id}")
def report(report_id: UUID):
    row = own_report(report_id)
    revision = latest_revision(report_id)
    job = one(
        "SELECT id,status,error FROM ops.jobs WHERE kind IN ('report','report_revision') AND payload->>'report_id'=:id AND user_id=:u ORDER BY created_at DESC LIMIT 1",
        {"id": str(report_id), "u": current_user()},
    )
    turns = all_rows(
        """SELECT id AS job_id,payload->>'question' AS question,status,
        result,error,created_at,computed_scope,computed_reads FROM ops.jobs
        WHERE kind IN ('report','report_revision') AND payload->>'report_id'=:id AND user_id=:u
        ORDER BY created_at,id""",
        {"id": str(report_id), "u": current_user()},
    )
    if revision:
        if not results.row_visible(revision):
            revision.update(spec=None, hidden="out_of_scope")
        revision = results.drop_scope(revision)
    return dict(row, latest_revision=revision, latest_job=job,
                turns=[results.cut_job(t) for t in turns])


@router.post("/reports/{report_id}/revisions", status_code=202)
def revise_report(report_id: UUID, body: ReportCreate, idempotency_key: Idempotency = None):
    own_report(report_id)
    AzureModels().require_chat()
    previous = latest_revision(report_id)
    prior = one(
        """SELECT * FROM ops.jobs WHERE kind IN ('report','report_revision') AND payload->>'report_id'=:id AND user_id=:u
        ORDER BY created_at DESC,id DESC LIMIT 1""",
        {"id": str(report_id), "u": current_user()},
    )
    values = body.model_dump(mode="json")
    if "filters" not in body.model_fields_set:
        values["filters"] = (
            previous["spec"].get("provenance", {}).get("filters", {})
            if previous
            else (prior or {}).get("payload", {}).get("filters", {})
        )
    if "template_id" not in body.model_fields_set:
        values["template_id"] = (
            previous["template_id"]
            if previous
            else (prior or {}).get("payload", {}).get("template_id")
        )

    def initialize(conn):
        # Serialize submission with the same resource lock used by report persistence.
        conn.execute(text("SELECT pg_advisory_xact_lock(hashtext(:r))"), {"r": str(report_id)})
        pending = one(
            """SELECT id FROM ops.jobs WHERE kind IN ('report','report_revision') AND payload->>'report_id'=:r AND user_id=:u
            AND status IN ('queued','running','retrying') LIMIT 1""",
            {"r": str(report_id), "u": current_user()},
            conn,
        )
        if pending:
            raise ServiceError(
                "report_busy",
                "Your report is still being prepared. Please wait for it to finish.",
                409,
            )
        current = one(
            "SELECT * FROM app.report_revisions WHERE report_id=:r ORDER BY revision DESC LIMIT 1",
            {"r": report_id},
            conn,
        )
        updates = {"previous_report": current["spec"].get("report_plan", {}) if current else None}
        if current and "filters" not in body.model_fields_set:
            updates["filters"] = current["spec"].get("provenance", {}).get("filters", {})
        if current and "template_id" not in body.model_fields_set:
            updates["template_id"] = current["template_id"]
        return updates

    return submit(
        "report_revision",
        dict(
            values,
            report_id=str(report_id),
            previous_report=previous["spec"].get("report_plan", {}) if previous else None,
        ),
        idempotency_key,
        initialize,
        pinned_pub={"id": previous["publication_id"] if previous else prior["publication_id"]}
        if previous or prior
        else None,
    )


@router.get("/profile")
def profile():
    who = person()
    return {
        "name": who["name"],
        "organization": "Fakhruddin Properties",
        "workspace": "Treppan Finance",
        "access_mode": "local_personas",
        "persona": who,
    }


@router.get("/exports")
def saved_exports():
    return {
        "exports": all_rows(
            """SELECT e.id,e.created_at,
        CASE WHEN e.brief_id IS NOT NULL THEN 'Finance brief'
             WHEN e.dashboard_spec IS NOT NULL THEN COALESCE(e.dashboard_spec->>'title','Dashboard')
             ELSE COALESCE(rr.spec->>'title','Report') END AS title,
        CASE WHEN e.brief_id IS NOT NULL THEN 'brief'
             WHEN e.dashboard_spec IS NOT NULL THEN 'dashboard' ELSE 'report' END AS kind,
        CASE WHEN e.relative_path LIKE '%.xlsx' THEN 'xlsx' ELSE 'pdf' END AS format,
        rr.report_id,rr.revision
        FROM app.exports e LEFT JOIN app.report_revisions rr ON rr.id=e.report_revision_id
        WHERE e.user_id=:u AND e.relative_path IS NOT NULL
        ORDER BY e.created_at DESC LIMIT 200""",
            {"u": current_user()},
        )
    }


@router.get("/reports/{report_id}/revisions")
def report_revisions(report_id: UUID):
    own_report(report_id)
    return {
        "revisions": all_rows(
            """SELECT id,revision,publication_id,question,template_id,created_at,
            spec->>'title' AS title FROM app.report_revisions
            WHERE report_id=:id ORDER BY revision""",
            {"id": report_id},
        )
    }


@router.get("/reports/{report_id}/revisions/{revision_id}")
def report_revision(report_id: UUID, revision_id: UUID):
    own_report(report_id)
    row = one(
        "SELECT * FROM app.report_revisions WHERE report_id=:r AND id=:id",
        {"r": report_id, "id": revision_id},
    )
    if not row:
        raise ServiceError("not_found", "Report revision not found.", 404)
    return results.drop_scope(results.require_visible(row))


@router.post("/reports/{report_id}/exports", status_code=202)
def export_report(report_id: UUID, body: ReportExportCreate, idempotency_key: Idempotency = None):
    own_report(report_id)
    revision = (
        report_revision(report_id, body.revision_id)
        if body.revision_id
        else latest_revision(report_id)
    )
    if not revision:
        raise ServiceError("report_not_ready", "Only a completed report can be exported.", 409)
    results.require_visible(one("SELECT computed_scope,computed_reads FROM app.report_revisions "
                                "WHERE id=:id", {"id": revision["id"]}), minimum="export")

    def initialize(conn):
        identifier = uuid4()
        conn.execute(
            text("""INSERT INTO app.exports(id,user_id,report_revision_id,computed_scope,
                                            computed_reads)
                    SELECT :id,:u,id,computed_scope,computed_reads FROM app.report_revisions
                    WHERE id=:r"""),
            {"id": identifier, "u": current_user(), "r": revision["id"]},
        )
        return {"export_id": str(identifier)}

    return submit(
        "export",
        {
            "report_id": str(report_id),
            "report_revision_id": str(revision["id"]),
            "format": body.format,
        },
        idempotency_key,
        initialize,
        pinned_pub={"id": revision["publication_id"]},
    )


@router.get("/exports/{export_id}/download")
def download_export(export_id: UUID):
    row = one("SELECT * FROM app.exports WHERE id=:id AND user_id=:u", {"id": export_id, "u": current_user()})
    if not row:
        raise ServiceError("not_found", "Export not found.", 404)
    results.require_visible(row, minimum="export")
    if not row["relative_path"]:
        raise ServiceError(
            "export_not_ready", "Export is still pending or failed; inspect its job.", 409
        )
    root = settings().export_dir.resolve()
    path = (root / row["relative_path"]).resolve()
    if not path.is_relative_to(root) or not path.is_file():
        raise ServiceError("export_unavailable", "Export file is unavailable.", 404)
    label = ("Brief" if row["brief_id"] else "Dashboard" if row["dashboard_spec"] is not None
             else "Report")
    if row["report_revision_id"]:
        revision = one(
            "SELECT revision FROM app.report_revisions WHERE id=:id",
            {"id": row["report_revision_id"]},
        )
        label += f"_Revision_{revision['revision']}"
    suffix = path.suffix.lstrip(".")
    filename = f"TreppanFinance_{label}_{row['created_at']:%Y-%m-%d}.{suffix}"
    return FileResponse(path, media_type=CONTENT_TYPES.get(suffix, "application/octet-stream"),
                        filename=filename)


# What each route needs (app/platform/access.py). A route missing here fails at import.
declare(router, {
    ("GET", "/report-templates"): signed_in(),
    ("POST", "/reports"): signed_in(),
    ("GET", "/reports"): signed_in(),
    ("GET", "/reports/{report_id}"): signed_in(),
    ("POST", "/reports/{report_id}/revisions"): signed_in(),
    ("GET", "/profile"): signed_in(),
    ("GET", "/exports"): signed_in(),
    ("GET", "/reports/{report_id}/revisions"): signed_in(),
    ("GET", "/reports/{report_id}/revisions/{revision_id}"): signed_in(),
    ("POST", "/reports/{report_id}/exports"): signed_in(),
    ("GET", "/exports/{export_id}/download"): signed_in(),
})
