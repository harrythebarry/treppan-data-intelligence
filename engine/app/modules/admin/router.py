"""Data admin: recently deleted, the audit, KPI definitions and sign-off, loads, source changes, the
refresh schedule and mapping suggestions (web/src/features/data/http/access.ts and admin.ts).

- `GET /deleted`, `POST /deleted/{type}/{id}:restore`: any signed-in person (their own; the data
  administrator everything).
- `GET /audit`: `admin`. Filters actor, type, object, q; `limit` to 100000 for an export.
- `GET /admin/kpis`: `certify` or `admin`; `POST /admin/kpis/{id}:certify`: `certify`.
- `GET /admin/loads`, `/admin/loads/{id}/controls`, `POST /admin/loads/{id}:activate`,
  `GET/PUT /admin/schedule`: `sources`.
- `GET /admin/source-changes`, `POST /admin/source-changes/{id}:explain`: `certify`.
- `GET /admin/mappings/suggestions`: `admin`.

Writes need an Idempotency-Key and a reason, and are audited.
"""

from fastapi import APIRouter, Depends, Query, Request

from app.brain import BrainError, BrainUnavailable, brain
from app.db import engine
from app.modules.figures.paging import page_of
from app.platform.access import needs, part, signed_in
from app.platform.actor import Actor
from app.platform.errors import DataError
from app.platform.http import PageParams, decode_cursor, encode_cursor, write

from . import service
from .schemas import ReasonIn, ScheduleIn

router = APIRouter(tags=["admin"])
SIGNED_IN = needs(signed_in())
ADMIN = needs(part("admin"))
CERTIFY = needs(part("certify"))
CATALOGUE = needs(part("certify", "admin"))
SOURCES = needs(part("sources"))


@router.get("/deleted")
def deleted(page: PageParams = Depends(), actor: Actor = Depends(SIGNED_IN)):
    with engine().begin() as conn:
        items = service.deleted(conn, actor)
    return page_of(items, page)


@router.post("/deleted/{type}/{object_id}:restore")
def restore(type: str, object_id: str, request: Request, actor: Actor = Depends(SIGNED_IN)):
    return write(request, lambda conn: service.restore(conn, actor, type, object_id))


@router.get("/audit")
def audit(actor_id: str | None = Query(None, alias="actor", max_length=80),
          type: str | None = Query(None, max_length=60),
          object: str | None = Query(None, max_length=120),
          q: str | None = Query(None, max_length=200),
          limit: int = Query(50, ge=1, le=100_000), cursor: str | None = Query(None, max_length=200),
          actor: Actor = Depends(ADMIN)):
    after = decode_cursor(cursor)
    if after is not None and (len(after) != 1 or not isinstance(after[0], int)):
        raise DataError("invalid", "The cursor is not valid.")
    with engine().connect() as conn:
        page = service.audit_page(conn, {"actor": actor_id, "type": type, "object": object, "q": q},
                                  limit, after[0] if after else None)
    last = page["rows"][-1]["id"] if page["more"] else None
    return {"items": page["items"], "next": encode_cursor([last]) if last is not None else None}


@router.get("/admin/kpis")
def kpis(page: PageParams = Depends(), actor: Actor = Depends(CATALOGUE)):
    with engine().connect() as conn:
        return page_of(service.kpis(conn, actor), page)


@router.post("/admin/kpis/{kpi_id}:certify")
def certify(kpi_id: str, body: ReasonIn, request: Request, actor: Actor = Depends(CERTIFY)):
    return write(request, lambda conn: service.certify(conn, actor, kpi_id, body.reason))


@router.get("/admin/loads")
def loads(page: PageParams = Depends(), actor: Actor = Depends(SOURCES)):
    return page_of(service.loads(), page)


@router.get("/admin/loads/{load_id}/controls")
def load_controls(load_id: str, actor: Actor = Depends(SOURCES)):
    return {"items": service.load_controls(load_id)}


@router.post("/admin/loads/{load_id}:activate")
def activate(load_id: str, body: ReasonIn, request: Request, actor: Actor = Depends(SOURCES)):
    return write(request, lambda conn: service.activate(conn, actor, load_id, body.reason))


@router.get("/admin/schedule")
def schedule(page: PageParams = Depends(), actor: Actor = Depends(SOURCES)):
    return page_of(service.schedule(), page)


@router.put("/admin/schedule/{connection_id}")
def set_schedule(connection_id: str, body: ScheduleIn, request: Request,
                 actor: Actor = Depends(SOURCES)):
    return write(request, lambda conn: service.set_schedule(conn, actor, connection_id,
                                                             body.model_dump()))


@router.get("/admin/source-changes")
def source_changes(page: PageParams = Depends(), actor: Actor = Depends(CERTIFY)):
    return page_of(service.source_changes(), page)


@router.post("/admin/source-changes/{item_id}:explain")
def explain(item_id: int, body: ReasonIn, request: Request, actor: Actor = Depends(CERTIFY)):
    return write(request, lambda conn: service.explain_change(conn, actor, item_id, body.reason))


@router.get("/admin/mappings/suggestions")
def mapping_suggestions(actor: Actor = Depends(ADMIN)):
    from app.analytics import filter_options
    from app.modules.access import service as access

    try:
        org = brain().org()
    except (BrainError, BrainUnavailable) as error:
        raise DataError("data_unavailable", "Brain's organisation could not be read.") from error
    from app import db

    options = filter_options(db.publication())
    mapped = {(m["kind"], m["brainId"]) for m in access.list_mappings()}
    projects = [{"name": p["label"], "company": p["business"], "code": p["value"]}
                for p in options["projects"]]
    return service.mapping_suggestions(org, mapped, list(options["businesses"]), projects)
