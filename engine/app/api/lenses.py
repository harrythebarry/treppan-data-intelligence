"""Data lenses and their findings. Access is applied here, when findings are read: a person
sees a finding only when every figure in it belongs to a domain their role opens, on the
business or project it is about."""

from datetime import date
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Query
from pydantic import Field
from sqlalchemy import text

from app.api.conversations import Idempotency
from app.contracts import StrictModel
from app.db import all_rows, engine, json_safe, one
from app.domain import model_for
from app.errors import ServiceError
from app.identity import current_user
from app.jobs import require_publication, submit
from app.lenses import (
    DISMISS_REASONS,
    JOB_KIND,
    add_event,
    check_measures,
    lenses_of,
    ordered_slice,
    project_names,
    readable,
    reader_rows,
    redact,
    task_target,
)
from app.modules.figures.domains import opens_whole
from app.platform.access import part as needs_part
from app.platform.actor import current_actor
from app.platform.routes import declare

router = APIRouter(tags=["lenses"])
FINDING_COLUMNS = """f.id, f.fingerprint, f.lens_id, f.check_id, f.polarity, f.severity, f.status,
    f.escalated, f.slice, f.window_key, f.window_label, f.measures, f.impact_aed, f.value,
    f.previous, f.unit, f.headline, f.narrative, f.trust, f.owner, f.score,
    f.surfaced_publication_id, f.first_publication_id, f.last_publication_id,
    f.resolved_publication_id, f.seen_count, f.dismissed_reason, f.dismissed_note,
    f.created_at, f.updated_at"""


class DismissBody(StrictModel):
    reason: Literal[DISMISS_REASONS]
    note: str = Field("", max_length=1000)


class FindingTask(StrictModel):
    owner_id: str = Field(min_length=1, max_length=60)
    title: str | None = Field(None, min_length=1, max_length=160)
    note: str = Field("", max_length=2000)
    due_date: date | None = None


def present(row, model):
    finding = json_safe(dict(row))
    finding["slice"] = ordered_slice(finding["slice"])
    context = (finding.get("evidence") or {}).get("context") or {}
    if context.get("parent"):
        context["parent"]["slice"] = ordered_slice(context["parent"].get("slice"))
    for part in (context.get("spread") or {}).get("top", []):
        part["slice"] = ordered_slice(part.get("slice"))
    lens = lenses_of(model).get(finding["lens_id"]) or {}
    check = next((c for c in lens.get("checks", []) if c["id"] == finding["check_id"]), {})
    finding["lens_title"] = lens.get("title", finding["lens_id"])
    finding["check_title"] = check.get("title", finding["check_id"])
    return finding


def visible_rows(rows):
    return readable(rows, project_names(require_publication()))


def lens_open(model, lens):
    """Whether this person may see the organisation's totals for every figure of a lens: what
    it needs to run one, and to see how many signals a run found."""
    return opens_whole(current_actor(), dict.fromkeys(
        m for check in lens["checks"] for m in check_measures(model, lens, check)))


def present_run(run, whole):
    """A run as this person may see it: its counts cover findings they may not know of."""
    return run if run is None or whole else {k: v for k, v in run.items()
                                             if k not in ("stats", "trust")}


def finding_for(finding_id, columns=FINDING_COLUMNS + ", f.evidence"):
    row = one(f"SELECT {columns} FROM app.findings f WHERE f.id=:id", {"id": finding_id})
    if not row or not visible_rows([row]):
        raise ServiceError("not_found", "Finding not found.", 404)
    return dict(row)


@router.get("/lenses")
def list_lenses():
    """Every lens with its last run on the current load and the open findings you can see."""
    pub = require_publication()
    model = model_for(pub["semantic_version"])
    runs = {r["lens_id"]: dict(r) for r in all_rows(
        """SELECT lens_id, status, historical, trust, stats, finished_at FROM ops.lens_runs
           WHERE publication_id=:p""", {"p": pub["id"]})}
    pending = {r["lens_id"] for r in all_rows(
        """SELECT payload->>'lens_id' AS lens_id FROM ops.jobs WHERE kind=:k
           AND publication_id=:p AND status IN ('queued','running','retrying')""",
        {"k": JOB_KIND, "p": pub["id"]})}
    findings = visible_rows(all_rows(
        """SELECT lens_id, severity, status, slice, measures FROM app.findings
           WHERE status IN ('open','acknowledged')"""))
    result = []
    for lens_id, lens in lenses_of(model).items():
        mine = [f for f in findings if f["lens_id"] == lens_id]
        result.append({
            "id": lens_id, "title": lens["title"], "objective": lens["objective"],
            "polarity": lens["polarity"], "owner": lens["owner"],
            "materiality_aed": lens.get("materiality_aed", 0), "budget": lens.get("budget", 3),
            "layers": lens.get("layers", []),
            "checks": [{"id": c["id"], "title": c.get("title", c["id"]),
                        "detector": c["detector"]} for c in lens["checks"]],
            "run": json_safe(present_run(runs.get(lens_id), lens_open(model, lens))),
            "pending": lens_id in pending,
            "open": {s: sum(1 for f in mine if f["severity"] == s and f["status"] == "open")
                     for s in ("high", "watch", "info")},
            "acknowledged": sum(1 for f in mine if f["status"] == "acknowledged"),
        })
    return {"as_of": str(pub["as_of"]), "lenses": result}


@router.get("/lenses/{lens_id}")
def get_lens(lens_id: str):
    pub = require_publication()
    model = model_for(pub["semantic_version"])
    lens = lenses_of(model).get(lens_id)
    if not lens:
        raise ServiceError("not_found", "Lens not found.", 404)
    runs = all_rows("""SELECT id, publication_id, as_of, status, historical, trust, stats,
                       lens_version, finished_at FROM ops.lens_runs WHERE lens_id=:l
                       ORDER BY as_of DESC, finished_at DESC LIMIT 10""", {"l": lens_id})
    whole = lens_open(model, lens)
    return {"lens": lens, "runs": json_safe([present_run(dict(r), whole) for r in runs])}


@router.post("/lenses/{lens_id}/run", status_code=202)
def run_lens(lens_id: str, idempotency_key: Idempotency = None):
    """Run a lens on the current load again. Lenses total the whole organisation, so only a
    person who sees all of it may start one."""
    pub = require_publication()
    model = model_for(pub["semantic_version"])
    if lens_id not in lenses_of(model):
        raise ServiceError("not_found", "Lens not found.", 404)
    if not lens_open(model, lenses_of(model)[lens_id]):
        raise ServiceError("forbidden", "Only a person who sees every business can run a "
                                        "lens.", 403)
    return submit(JOB_KIND, {"lens_id": lens_id}, idempotency_key, pinned_pub=pub)


@router.get("/findings")
def list_findings(
    lens: str | None = Query(None, max_length=60),
    status: Literal["open", "acknowledged", "dismissed", "resolved", "active", "all"] = "active",
    polarity: Literal["risk", "opportunity", "trust"] | None = None,
    severity: Literal["high", "watch", "info"] | None = None,
    business: str | None = Query(None, max_length=100),
    project: str | None = Query(None, max_length=40),
    surfaced: bool = False,
    limit: int = Query(100, ge=1, le=500),
):
    """Findings you can see, largest score first. 'active' means open or acknowledged;
    surfaced=true keeps the ones the lenses put forward on the current load."""
    pub = require_publication()
    model = model_for(pub["semantic_version"])
    where, params = [], {}
    if status == "active":
        where.append("f.status IN ('open','acknowledged')")
    elif status != "all":
        where.append("f.status=:status")
        params["status"] = status
    for key, value in (("lens_id", lens), ("polarity", polarity), ("severity", severity)):
        if value:
            where.append(f"f.{key}=:{key}")
            params[key] = value
    if business:
        where.append("f.slice->>'business'=:business")
        params["business"] = business
    if project:
        where.append("f.slice->>'project'=:project")
        params["project"] = project
    if surfaced:
        where.append("f.surfaced_publication_id=:pub")
        params["pub"] = pub["id"]
    rows = visible_rows(all_rows(
        f"""SELECT {FINDING_COLUMNS} FROM app.findings f
            {'WHERE ' + ' AND '.join(where) if where else ''}
            ORDER BY CASE f.status WHEN 'open' THEN 0 WHEN 'acknowledged' THEN 1
                     WHEN 'dismissed' THEN 2 ELSE 3 END, f.score DESC, f.id""", params))
    return {"as_of": str(pub["as_of"]), "findings": [present(r, model) for r in rows[:limit]],
            "total": len(rows)}


@router.get("/findings/{finding_id}")
def get_finding(finding_id: UUID):
    pub = require_publication()
    row = finding_for(finding_id)
    row = redact(row, reader_rows(row), project_names(pub))
    finding = present(row, model_for(pub["semantic_version"]))
    finding["events"] = json_safe([dict(r) for r in all_rows(
        """SELECT e.id, e.kind, e.actor, e.detail, e.created_at, b.as_of
           FROM app.finding_events e LEFT JOIN ops.publications p ON p.id=e.publication_id
           LEFT JOIN ops.batches b ON b.id=p.batch_id
           WHERE e.finding_id=:f ORDER BY e.id""", {"f": finding_id})])
    finding["history"] = json_safe([dict(r) for r in all_rows(
        """SELECT r.as_of, r.historical, s.value, s.previous, s.impact_aed, s.fired, s.kept,
                  s.severity, s.reason
           FROM ops.lens_signals s JOIN ops.lens_runs r ON r.id=s.run_id
           WHERE s.fingerprint=:fp ORDER BY r.as_of""", {"fp": row["fingerprint"]})])
    finding["tasks"] = json_safe([dict(r) for r in all_rows(
        """SELECT id, title, owner_id, work_status, target_met, closed_at FROM app.tasks
           WHERE finding_id=:f ORDER BY created_at""", {"f": finding_id})])
    return finding


def change_status(finding_id, allowed, status, kind, detail, extra_sql="", extra=None):
    row = finding_for(finding_id)
    if row["status"] not in allowed:
        raise ServiceError("invalid_state", f"A {row['status']} finding cannot be {kind}.", 409)
    pub = require_publication()
    with engine().begin() as conn:
        conn.execute(text(f"""UPDATE app.findings SET status=:s{extra_sql}, updated_at=now()
                              WHERE id=:id"""), {"s": status, "id": finding_id, **(extra or {})})
        add_event(conn, finding_id, pub["id"], kind, current_user(), detail)
    return get_finding(finding_id)


@router.post("/findings/{finding_id}/acknowledge")
def acknowledge(finding_id: UUID):
    return change_status(finding_id, ("open",), "acknowledged", "acknowledged", {})


@router.post("/findings/{finding_id}/dismiss")
def dismiss(finding_id: UUID, body: DismissBody):
    """Dismiss with a reason. The finding stays quiet until it grows past 1.5 times its
    impact now."""
    row = finding_for(finding_id)
    return change_status(
        finding_id, ("open", "acknowledged"), "dismissed", "dismissed",
        {"reason": body.reason, "note": body.note, "impact_aed": float(row["impact_aed"])},
        ", dismissed_reason=:r, dismissed_note=:n, dismissed_impact_aed=impact_aed",
        {"r": body.reason, "n": body.note})


@router.post("/findings/{finding_id}/task", status_code=201)
def task_from_finding(finding_id: UUID, body: FindingTask):
    """Raise a task on the figure behind a finding; the task closes only when the figure
    moves to the target on a later load."""
    from app.api.workspace import TaskCreate, create_task

    pub = require_publication()
    model = model_for(pub["semantic_version"])
    row = finding_for(finding_id)
    lens = lenses_of(model).get(row["lens_id"])
    target = lens and task_target(model, lens, row)
    if not target:
        raise ServiceError("invalid_request", "This finding has no single figure to move, so "
                                              "it cannot become a task.", 422)
    measure, filters, period, op, value = target
    created = create_task(TaskCreate(
        title=body.title or row["headline"][:160], note=body.note, measure=measure,
        filters={k: v for k, v in filters.items() if v is not None}, period=period,
        target_op=op, target_value=value, owner_id=body.owner_id, due_date=body.due_date,
        source={"finding_id": str(finding_id), "lens_id": row["lens_id"]}))
    with engine().begin() as conn:
        conn.execute(text("UPDATE app.tasks SET finding_id=:f WHERE id=:t"),
                     {"f": finding_id, "t": created["id"]})
        add_event(conn, finding_id, pub["id"], "task_created", current_user(),
                  {"task_id": str(created["id"])})
    return {"task_id": str(created["id"]), "finding_id": str(finding_id)}


# What each route needs (app/platform/access.py). A route missing here fails at import.
declare(router, {
    ("GET", "/lenses"): needs_part("lens"),
    ("GET", "/lenses/{lens_id}"): needs_part("lens"),
    ("POST", "/lenses/{lens_id}/run"): needs_part("lens"),
    ("GET", "/findings"): needs_part("lens"),
    ("GET", "/findings/{finding_id}"): needs_part("lens"),
    ("POST", "/findings/{finding_id}/acknowledge"): needs_part("lens"),
    ("POST", "/findings/{finding_id}/dismiss"): needs_part("lens"),
    ("POST", "/findings/{finding_id}/task"): needs_part("lens"),
})
