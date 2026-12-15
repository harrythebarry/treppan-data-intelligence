"""Figures: the KPI catalogue, figures, the widget library, widget data, slicer choices, the
evidence behind a figure and export (web/src/features/data/http/figures.ts).

Every route needs a signed-in person; the figures service applies scope and levels to each
figure (a figure outside them answers 403 `out_of_scope`). Export needs `export` on the
widget's domains and is a write (Idempotency-Key, audited).
"""

from typing import Literal

from fastapi import APIRouter, Depends, Query, Request

from app.platform.access import needs, signed_in
from app.platform.actor import Actor
from app.platform.http import PageParams, write

from . import service
from .paging import page_of
from .schemas import FiltersIn

router = APIRouter(tags=["figures"])
SIGNED_IN = needs(signed_in())


@router.get("/kpis")
def kpis(page: PageParams = Depends(), actor: Actor = Depends(SIGNED_IN)):
    return page_of(service.kpis(actor), page)


@router.get("/kpis/{kpi_id}")
def kpi(kpi_id: str, actor: Actor = Depends(SIGNED_IN)):
    return service.kpi(actor, kpi_id)


@router.get("/figures")
def figure(kpi: str = Query(..., max_length=60), slice: str | None = Query(None, max_length=120),
           load: str | None = Query(None, max_length=60), period: str | None = Query(None, max_length=40),
           actor: Actor = Depends(SIGNED_IN)):
    return service.figure(actor, kpi, slice or service.GROUP, load=load, period=period)


@router.get("/figures/transactions")
def transactions(kpi: str = Query(..., max_length=60), slice: str | None = Query(None, max_length=120),
                 limit: int = Query(20, ge=1, le=200), actor: Actor = Depends(SIGNED_IN)):
    return service.transactions(actor, kpi, slice or service.GROUP, limit=limit)


@router.post("/widgets/{widget_id}:export")
def export_widget(widget_id: str, body: FiltersIn, request: Request,
                  actor: Actor = Depends(SIGNED_IN)):
    filters = body.model_dump(exclude_none=True)
    return write(request, lambda conn: service.export_widget(conn, actor, widget_id, filters))


@router.get("/widgets")
def widgets(page: PageParams = Depends(), actor: Actor = Depends(SIGNED_IN)):
    return page_of([_public(w) for w in service.widgets(actor)], page)


@router.get("/widgets/{widget_id}")
def widget(widget_id: str, actor: Actor = Depends(SIGNED_IN)):
    return _public(service.widget(actor, widget_id))


@router.get("/widgets/{widget_id}/data")
def widget_data(widget_id: str, period: str | None = Query(None, max_length=40),
                company: str | None = Query(None, max_length=120),
                project: str | None = Query(None, max_length=120),
                cross: str | None = Query(None, max_length=120),
                compare: Literal["last_year"] | None = Query(None),
                actor: Actor = Depends(SIGNED_IN)):
    return service.widget_data(actor, widget_id, {
        "period": period, "company": company, "project": project, "cross": cross,
        "compare": compare})


@router.get("/dimensions")
def dimensions(actor: Actor = Depends(SIGNED_IN)):
    return service.dimensions(actor)


@router.get("/evidence/figure")
def figure_evidence(kpi: str = Query(..., max_length=60), slice: str | None = Query(None, max_length=120),
                    actor: Actor = Depends(SIGNED_IN)):
    return service.figure_evidence(actor, kpi, slice or service.GROUP)


def _public(w: dict) -> dict:
    """A widget as the app reads it: the engine's element spec stays inside."""
    return {k: v for k, v in w.items() if k not in ("spec", "source")}
