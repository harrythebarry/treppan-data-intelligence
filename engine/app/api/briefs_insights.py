from datetime import datetime
from zoneinfo import ZoneInfo

from fastapi import APIRouter
from fastapi.responses import JSONResponse

from app.ai import AzureModels
from app.analytics import find_chart
from app.api.conversations import Idempotency
from app.api.export_routes import published
from app.config import settings
from app.contracts import BriefCreate, InsightCreate
from app.dashboards import ChartSpec, TileSpec, check_chart
from app.db import json_safe, one
from app.domain import model_for
from app.errors import ServiceError
from app.identity import current_user
from app.jobs import require_publication, submit
from app.platform import results
from app.platform.access import signed_in
from app.platform.routes import declare
from app.semantic_model import MetricRequest, compile_request

router = APIRouter(tags=["brief and insights"])


def today():
    return datetime.now(ZoneInfo(settings().app_timezone)).date().isoformat()


def cached_brief(pub):
    """Today's brief, unless it was worked out with levels or a scope the reader no longer
    holds: then there is none, and it is drawn again (the stored-results rule)."""
    row = one(
        """SELECT id,day,revision,content,created_at,computed_scope,computed_reads
        FROM app.briefs
        WHERE user_id=:u AND day=:d AND publication_id=:p ORDER BY revision DESC LIMIT 1""",
        {"u": current_user(), "d": today(), "p": pub["id"]},
    )
    if row is None or not results.row_visible(row):
        return None
    return results.drop_scope(row)


@router.get("/briefs/today")
def get_brief():
    row = cached_brief(require_publication())
    if not row:
        raise ServiceError("brief_not_generated", "Generate the brief with POST /briefs/daily.",
                           404)
    return row


@router.post("/briefs/daily", status_code=202)
def generate_brief(body: BriefCreate, idempotency_key: Idempotency = None):
    pub = require_publication()
    cached = cached_brief(pub)
    if cached and not body.regenerate:
        return JSONResponse(status_code=200, content=json_safe({"cached": True, **cached}))
    AzureModels().require_chat()
    key = idempotency_key or (f"brief:{today()}:{pub['id']}" if not body.regenerate else None)
    return submit("brief", {"day": today(), "regenerate": body.regenerate}, key, pinned_pub=pub)


def check_target(pub, body):
    """The figure or chart must exist and be drawable before a model is asked about it."""
    model = model_for(pub["semantic_version"])
    try:
        if body.target_type == "metric":
            tile = TileSpec.model_validate(body.element) if body.element \
                else TileSpec(measure=body.target_id)
            if tile.measure not in model.measures:
                raise ServiceError("unknown_metric", "That figure is not in the KPI catalogue.",
                                   404)
            compile_request(model, MetricRequest(measures=[tile.measure], filters=tile.filters,
                                                 period=tile.period), {}, pub["as_of"])
        elif body.element:
            reason = check_chart(model, ChartSpec.model_validate(body.element))
            if reason:
                raise ServiceError("invalid_request", reason, 422)
        else:
            find_chart(model, body.target_id)
    except ValueError as error:  # a malformed element
        raise ServiceError("invalid_request", "The element is not a tile or chart "
                                              "specification.", 422) from error


@router.post("/insights", status_code=202)
def generate_insight(body: InsightCreate, idempotency_key: Idempotency = None):
    pub = published(body.publication_id) if body.publication_id else require_publication()
    check_target(pub, body)
    AzureModels().require_chat()
    return submit("insight", body.model_dump(mode="json"), idempotency_key, pinned_pub=pub)


# What each route needs (app/platform/access.py). A route missing here fails at import.
declare(router, {
    ("GET", "/briefs/today"): signed_in(),
    ("POST", "/briefs/daily"): signed_in(),
    ("POST", "/insights"): signed_in(),
})
