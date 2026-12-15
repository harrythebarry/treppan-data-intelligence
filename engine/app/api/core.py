import csv
from io import StringIO
from typing import Annotated, Literal

from fastapi import APIRouter, Query
from fastapi.responses import Response
from pydantic import Field
from sqlalchemy import text

from app import analytics
from app.config import settings
from app.contracts import Filters, StrictModel
from app.db import all_rows, engine, json_safe, one, publication, publications
from app.errors import ServiceError
from app.identity import current_user, person, personas
from app.jobs import require_publication
from app.modules.ask import egress
from app.modules.figures.domains import at_level, opens_whole
from app.platform import audit
from app.platform.access import part, public, signed_in
from app.platform.actor import current_actor
from app.platform.routes import declare
from app.semantic_model import MetricRequest, clear_review_cache, drill, run_request

router = APIRouter()


class ElementRender(StrictModel):
    kind: Literal["tile", "chart"]
    element: dict
    filters: Filters = Field(default_factory=Filters)


class MetricQuery(StrictModel):
    request: MetricRequest
    filters: Filters = Field(default_factory=Filters)


class ChartDrill(StrictModel):
    chart: dict
    value: str | int | float = Field(description="The category clicked")
    series_value: str | None = Field(None, max_length=200)
    to: str = Field(min_length=1, max_length=40, description="The dimension to break it down by")
    filters: Filters = Field(default_factory=Filters)


class DrillRequest(StrictModel):
    measure: str = Field(min_length=1, max_length=60)
    filters: dict[str, str | list[str]] = Field(default_factory=dict)
    page_filters: Filters = Field(default_factory=Filters)
    period: str | None = None
    breakdown: str | None = None
    limit: int = Field(50, ge=1, le=200)
    offset: int = Field(0, ge=0)


def page(filters):
    return filters.model_dump(mode="json", exclude_none=True)


@router.get("/health/live", tags=["health"])
def live():
    """Public: the process answers. No data."""
    return {"status": "ok", "version": "0.3.0"}


@router.get("/health/ready", tags=["health"])
def ready():
    """Public: the database answers and a load is published. No data, no configuration."""
    with engine().connect() as conn:
        conn.execute(text("SELECT 1"))
    require_publication()
    cfg = settings()
    return {"status": "ready", "database": True, "data": True,
            "chat_configured": cfg.chat_configured,
            "embeddings_configured": cfg.embeddings_configured}


def _said_of(quality: dict | None) -> dict:
    """A load's quality, without what counts the whole group's records (its customers, contracts and accounts, and the
    items to watch) unless the person looks after the sources or the sign-off, as /controls and /watch ask."""
    actor = current_actor()
    if actor.has("sources") or actor.has("certify"):
        return dict(quality or {})
    return {k: v for k, v in (quality or {}).items() if k not in ("rows", "watch_items")}


@router.get("/data/status", tags=["data"])
def data_status():
    pub = require_publication()
    entries = one(
        """SELECT COUNT(*) AS total, COUNT(*) FILTER(WHERE status='approved') AS approved
        FROM semantic.catalog_entries WHERE semantic_version=:v""",
        {"v": pub["semantic_version"]},
    )
    cfg = settings()
    return {
        "workspace_epoch": str(one("SELECT epoch FROM ops.workspace_state WHERE singleton")["epoch"]),
        "publication_id": pub["id"], "snapshot_id": pub["batch_id"],
        "loaded_at": pub["loaded_at"], "as_of": pub["as_of"], "label": pub["label"],
        "source_as_of": pub["as_of"], "quality": _said_of(pub["quality"]),
        "sample": bool((pub["quality"] or {}).get("sample")),
        "context": dict(entries, semantic_version=pub["semantic_version"]),
        # Ready only when the model is set up and may be used on the data that is live now.
        "ai": {"chat_configured": cfg.chat_configured and egress.allowed("chat"),
               "embeddings_configured": cfg.embeddings_configured and egress.allowed("embedding"),
               "endpoint": cfg.model_endpoint_label},
        "source": (pub["quality"] or {}).get("source", "Finance extracts"),
    }


@router.get("/context", tags=["context"])
def inspect_context(
    status: Literal["approved", "draft", "all"] = "approved",
    limit: int = Query(100, ge=1, le=200),
    offset: int = Query(0, ge=0),
):
    pub = require_publication()
    rows = all_rows(
        """SELECT id,kind,title,content,status,origin,review_status,source_description,binding
        FROM semantic.catalog_entries WHERE semantic_version=:v AND (:s='all' OR status=:s)
        ORDER BY kind,id LIMIT :limit OFFSET :offset""",
        {"v": pub["semantic_version"], "s": status, "limit": limit, "offset": offset},
    )
    return {"semantic_version": pub["semantic_version"], "entries": rows, "limit": limit,
            "offset": offset}


@router.get("/me", tags=["people"])
def me():
    return {"person": person(), "people": list(personas().values())}


@router.get("/filters", tags=["finance"])
def filters():
    return analytics.filter_options(require_publication())


@router.get("/filters/values", tags=["finance"])
def filter_values(
    dimension: Annotated[list[str], Query(min_length=1, max_length=10)],
    business: Annotated[str | None, Query(max_length=100)] = None,
    entity: Annotated[str | None, Query(max_length=40)] = None,
    project: Annotated[str | None, Query(max_length=40)] = None,
):
    """The values each dimension filter offers, within access and the page's scope filters."""
    scope = {"business": business, "entity": entity, "project": project}
    return {"dimensions": analytics.dimension_values(require_publication(), dimension, scope)}


@router.get("/catalog", tags=["finance"])
def catalog():
    return analytics.catalog(require_publication())


@router.get("/dashboards/templates", tags=["finance"])
def dashboard_templates():
    return {"templates": analytics.templates(require_publication())}


@router.get("/dashboards/standard/{template_id}", tags=["finance"])
def standard_dashboard(template_id: str, filters: Annotated[Filters, Query()]):
    return analytics.standard_dashboard(require_publication(), template_id, page(filters))


@router.post("/elements/render", tags=["finance"])
def render_element(body: ElementRender):
    """Render one tile or chart specification on the current load."""
    return analytics.render_element(require_publication(), body.kind, body.element,
                                    page(body.filters))


@router.post("/charts/drill", tags=["finance"])
def drill_chart(body: ChartDrill):
    """The chart one level down from the point clicked: the value becomes a filter and the
    chart is drawn by the dimension chosen."""
    return {"chart": analytics.drill_chart(require_publication(), body.chart, body.value,
                                           body.to, body.series_value, page(body.filters))}


@router.post("/metrics/query", tags=["finance"])
def metrics_query(body: MetricQuery):
    return run_request(require_publication(), body.request, page(body.filters))


@router.post("/drill", tags=["finance"])
def drill_figure(body: DrillRequest):
    """The figure, a breakdown by one dimension, and the transactions behind it."""
    return drill(require_publication(), body.measure, body.filters, page(body.page_filters),
                 period=body.period, breakdown=body.breakdown, limit=body.limit,
                 offset=body.offset)


@router.post("/drill/export", tags=["finance"])
def drill_export(body: DrillRequest):
    """The transactions behind a figure as CSV, up to the query row cap."""
    cfg = settings()
    with at_level("export"):
        result = drill(require_publication(), body.measure, body.filters,
                       page(body.page_filters), period=body.period,
                       limit=min(cfg.max_query_rows, 1000), offset=0)
    rows = result["rows"]
    out = StringIO()
    writer = csv.writer(out)
    writer.writerow([rows["column_metadata"][c]["label"] for c in rows["columns"]])
    for row in rows["rows"]:
        writer.writerow([row[c] for c in rows["columns"]])
    name = body.measure.lower() + "_transactions.csv"
    return Response(out.getvalue(), media_type="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="{name}"'})


@router.get("/loads", tags=["data"])
def loads():
    active = require_publication()
    result = []
    for pub in publications():
        quality = _said_of(pub["quality"])
        result.append({
            "publication_id": str(pub["id"]), "as_of": str(pub["as_of"]), "label": pub["label"],
            "loaded_at": pub["loaded_at"], "active": pub["id"] == active["id"],
            "sample": bool(quality.get("sample")), "rows": quality.get("rows", {}),
            "controls_passed": quality.get("controls_passed"),
            "controls_total": quality.get("controls_total"),
            "watch_items": quality.get("watch_items"),
        })
    return {"loads": result}


@router.post("/loads/{publication_id}/activate", tags=["data"])
def activate_load(publication_id: str):
    """Make a load the current one. Stands in for the next scheduled load arriving."""
    pub = publication(publication_id)
    if not pub:
        raise ServiceError("not_found", "Load not found.", 404)
    with engine().begin() as conn:
        conn.execute(text("UPDATE ops.active_publication SET publication_id=:id WHERE singleton"),
                     {"id": publication_id})
        audit.record(conn, "load.activated", "load", publication_id)
    from app.lenses import schedule_runs

    schedule_runs(pub, "system:lens")  # a lens watches for the organisation, not for this person
    return {"publication_id": publication_id, "as_of": str(pub["as_of"]), "label": pub["label"]}


@router.get("/controls", tags=["data"])
def controls():
    pub = require_publication()
    rows = all_rows(
        """SELECT control_id,label,source_report,expected_aed,actual_aed,difference_aed,status,measures
        FROM ops.control_results WHERE batch_id=:b ORDER BY status DESC, control_id""",
        {"b": pub["batch_id"]})
    shown = []
    for row in rows:
        row = dict(row)
        if not opens_whole(current_actor(), row["measures"]):
            # Whether a control passes is the source owner's business; its totals are figures.
            row.update(expected_aed=None, actual_aed=None, difference_aed=None, closed=True)
        shown.append(row)
    # Amounts travel as strings, never as floats.
    return {"as_of": str(pub["as_of"]), "controls": json_safe(shown),
            "passed": sum(r["status"] == "pass" for r in rows), "total": len(rows)}


@router.get("/watch", tags=["data"])
def watch():
    pub = require_publication()
    rows = all_rows(
        """SELECT id,kind,subject,detail,measures,status,created_at FROM ops.watch_items
        WHERE batch_id=:b ORDER BY status DESC, id""", {"b": pub["batch_id"]})
    return {"as_of": str(pub["as_of"]), "items": rows,
            "open": sum(r["status"] == "open" for r in rows)}


@router.post("/watch/{item_id}/explain", tags=["data"])
def explain_watch(item_id: int):
    """The data owner has explained this item; its KPIs leave review."""
    with engine().begin() as conn:
        updated = conn.execute(
            text("UPDATE ops.watch_items SET status='explained' WHERE id=:id RETURNING id"),
            {"id": item_id}).first()
    if not updated:
        raise ServiceError("not_found", "Watch item not found.", 404)
    clear_review_cache()
    return {"id": item_id, "status": "explained", "by": current_user()}


# What each route needs (app/platform/access.py). A route missing here fails at import.
declare(router, {
    ("GET", "/health/live"): public(),
    ("GET", "/health/ready"): public(),
    ("GET", "/data/status"): signed_in(),
    ("GET", "/context"): signed_in(),
    ("GET", "/me"): signed_in(),
    ("GET", "/filters"): signed_in(),
    ("GET", "/filters/values"): signed_in(),
    ("GET", "/catalog"): signed_in(),
    ("GET", "/dashboards/templates"): signed_in(),
    ("GET", "/dashboards/standard/{template_id}"): signed_in(),
    ("POST", "/elements/render"): signed_in(),
    ("POST", "/charts/drill"): signed_in(),
    ("POST", "/metrics/query"): signed_in(),
    ("POST", "/drill"): signed_in(),
    ("POST", "/drill/export"): signed_in(),
    ("GET", "/loads"): signed_in(),
    ("POST", "/loads/{publication_id}/activate"): part("sources"),
    ("GET", "/controls"): part("sources", "certify"),
    ("GET", "/watch"): part("sources", "certify"),
    ("POST", "/watch/{item_id}/explain"): part("certify"),
})
