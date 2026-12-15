"""The stored widget library (di.figures_widgets), seeded from the nine standard views and the
template library on first use. A widget holds the app's definition (type, title, KPI request,
route, domain) and the engine's element spec it is computed from; never a figure."""

from __future__ import annotations

import json
import re
from collections.abc import Mapping

from sqlalchemy import text

from app.db import engine
from app.domain import registry_model
from app.platform import audit
from app.platform.actor import acting_as, system_actor
from app.platform.errors import DataError

from .domains import domain_of

TRACKED_PREFIX = "w-tracked-"
GROUP_BY = {"project": "project", "business": "company", "month": "month",
            "ageing_bucket": "age", "entity": "entity", "unit": "unit"}
TIME = ("month", "quarter", "due_month", "due_week", "tax_period")
PART_TO_WHOLE = ("donut", "pie", "treemap")
LINE_KINDS = ("line", "area", "combo")


def widget_type(kind: str, chart: Mapping) -> str | None:
    """The app's widget type for an element, or None when the app has no shape for it."""
    if kind in ("tile", "list", "checklist"):
        return {"tile": "kpi"}.get(kind, kind)
    if chart.get("bridge"):
        return None
    group = chart.get("group_by") or []
    measures = chart.get("measures") or []
    time = bool(group) and group[0] in TIME
    if chart["kind"] == "table" or chart["kind"] in ("heatmap", "waterfall"):
        return "table"
    if time and len(group) == 1 and not chart.get("series"):
        if chart["kind"] in LINE_KINDS or len(measures) > 1:
            return "line"
        return "columns"
    if len(group) == 1 and len(measures) == 1 and not chart.get("series"):
        return "bar"
    return "table"


def _slug(text_: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text_.lower()).strip("-")


def library(model=None) -> list[dict]:
    """Every widget the standard views and templates offer, in their order, without repeats."""
    model = model or registry_model()
    out, seen, order = [], set(), 0

    def add(widget_id, type_, title, element, kind, source, wide=False):
        nonlocal order
        if widget_id in seen:
            return
        measures = element.get("measures") or [element.get("measure")]
        if any(m not in model.measures for m in measures):
            return
        seen.add(widget_id)
        order += 1
        group = element.get("group_by") or []
        request = {"kpi": measures[0]}
        if group:
            request["groupBy"] = GROUP_BY.get(group[0], "item")
        else:
            request["slice"] = "Group"
        out.append({"id": widget_id, "type": type_, "title": title[:120], "kpi": measures[0],
                    "domain": domain_of(measures[0]),
                    "route": "certified" if len(measures) == 1 and not group else "composed",
                    "request": request, "spec": {"kind": kind, "element": element},
                    "source": source, "wide": wide, "sort_order": order})

    sources = [("view", d) for d in model.dashboards.values()] + \
              [("template", t) for t in model.templates.values()]
    for origin, raw in sources:
        default = raw.get("default_period")
        for section in raw.get("sections", []):
            for tile in section.get("tiles", []):
                element = dict(tile)
                if default and not element.get("period"):
                    element["period"] = default
                suffix = "" if not tile.get("filters") else "-" + _slug(tile.get("label") or "filtered")
                label = tile.get("label") or model.measures.get(tile["measure"], {}).get("label", "")
                add(f"w-{tile['measure'].lower().replace('_', '-')}{suffix}", "kpi", label, element, "tile",
                    f"{origin}:{raw['id']}")
            for chart in section.get("charts", []):
                type_ = widget_type("chart", chart)
                if type_ is None:
                    continue
                element = dict(chart)
                if default and not element.get("period"):
                    element["period"] = default
                add(f"w-{raw['id']}-{chart['id']}".replace("_", "-"), type_, chart.get("title") or
                    chart["id"], element, "chart", f"{origin}:{raw['id']}",
                    wide=type_ == "table")
    # Close by entity, as a list and as a checklist (the close view's own shapes).
    add("w-close-entities", "list", "Month-end close by entity",
        {"measures": ["OPEN_PERIODS"], "group_by": ["entity"]},
        "list", "view:close_and_controls")
    add("w-close-checklist", "checklist", "Periods still to close",
        {"measures": ["OPEN_PERIODS"], "group_by": ["entity", "month"], "period": "all",
         "filters": {"close_status": "Open"}}, "checklist", "view:close_and_controls", wide=True)
    return out


def ensure_seeded(conn) -> None:
    if conn.execute(text("SELECT EXISTS (SELECT 1 FROM di.figures_widgets)")).scalar():
        return
    with acting_as(system_actor("system:schedule")):
        count = 0
        for w in library():
            count += conn.execute(text(
                """INSERT INTO di.figures_widgets(id,type,title,kpi,domain,route,request,spec,source,
                                                  wide,sort_order,created_by)
                   VALUES(:id,:type,:title,:kpi,:domain,:route,CAST(:request AS jsonb),
                          CAST(:spec AS jsonb),:source,:wide,:sort_order,'system:schedule')
                   ON CONFLICT (id) DO NOTHING"""),
                {**w, "request": json.dumps(w["request"]), "spec": json.dumps(w["spec"])}).rowcount
        if count:
            audit.record(conn, "widgets.seeded", "widget_library", "standard",
                         after={"count": count}, reason="Library seeded on first use")


def present(row: Mapping) -> dict:
    out = {"id": row["id"], "type": row["type"], "title": row["title"], "kpi": row["kpi"],
           "request": row["request"], "route": row["route"], "domain": row["domain"],
           "source": row["source"], "spec": row["spec"]}
    if row["wide"]:
        out["wide"] = True
    return out


def stored_widgets() -> list[dict]:
    with engine().begin() as conn:
        ensure_seeded(conn)
        return [present(r) for r in conn.execute(text(
            """SELECT * FROM di.figures_widgets WHERE deleted_at IS NULL
               ORDER BY sort_order, id""")).mappings()]


def stored_widget(widget_id: str) -> dict:
    with engine().begin() as conn:
        ensure_seeded(conn)
        row = conn.execute(text(
            "SELECT * FROM di.figures_widgets WHERE id=:id AND deleted_at IS NULL"),
            {"id": widget_id}).mappings().first()
    if row is None:
        raise DataError("not_found", "No such widget.")
    return present(row)
