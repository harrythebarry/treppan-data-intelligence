"""The records behind one row of a table tile."""

from __future__ import annotations

from app.domain import model_for
from app.errors import ServiceError
from app.modules.figures import adapter
from app.modules.figures import service as figures
from app.modules.figures.domains import domains_of_measures, reading_scope
from app.platform.actor import Actor, acting_as
from app.platform.errors import DataError
from app.semantic_model import drill

LINES = 20
TIME = ("month", "quarter")


def behind(actor: Actor, widget_id: str, name: str, filters: dict) -> dict:
    """`name` is the row as the tile shows it: the group's value, or several joined by " · ". The figure service and the
    SQL boundary check the reader's levels and rows; where only the records are closed, nothing is listed."""
    with acting_as(actor):
        pub = figures.active_load()
        w = figures.widget(actor, widget_id)
        element = (w.get("spec") or {}).get("element") or {}
        group = list(element.get("group_by") or [])
        if w["type"] == "kpi" or not group:
            raise DataError("not_found", "This tile has no rows to open.")
        measures = figures.widget_measures(w)
        if not w["visible"]:
            raise DataError("out_of_scope", "These figures are outside your access.")
        model = model_for(pub["semantic_version"])
        page, _ = figures.page_from_filters(actor, pub, filters, reading_scope(domains_of_measures(measures)))
        found = next((r for r in adapter.dataset(pub, element, page)["rows"]
                      if " · ".join(adapter.label(r[d], d) for d in group) == name), None)
        if found is None:
            raise DataError("not_found", "No such row on this tile now.")
        cut, when = dict(element.get("filters") or {}), None
        for d in group:
            value = found[d]
            if d in TIME and (day := adapter.as_day(value)):
                when = f"{day:%Y-%m}" if d == "month" else f"{day.year}-Q{(day.month + 2) // 3}"
            elif value is None or model.dimensions[d].get("time"):
                raise DataError("invalid", "This row cannot be opened on its own.")
            else:
                cut[d] = str(value)
        period = when or page.get("period") or element.get("period")
        page = {k: v for k, v in page.items() if k != "period" and k not in cut}
        last = None
        for measure_id in measures:          # a ratio's own rows may not list; the next measure's do
            try:
                result = drill(pub, measure_id, filters=cut, page_filters=page, period=period, limit=LINES)
                break
            except DataError:
                raise
            except ServiceError as error:
                last = error
        else:
            raise DataError("invalid", "This row cannot be opened on its own.") from last
    if result["rows_closed"]:
        raise DataError("out_of_scope", "The records behind this row are outside your access.")
    measure = model.measures[measure_id]
    source = model.views[measure["view"]].get("label") or measure["view"].removeprefix("v_").replace("_", " ").capitalize()
    lines = []
    for r in result["rows"]["rows"]:
        t = figures.present_transaction(r, measure)
        lines.append({"source": source, "line": " · ".join(x for x in (t["ref"], t["where"], t["note"]) if x),
                      **({"amount": t["amount"]} if t["amount"] is not None else {})})
    place = next((str(found[d]) for d in ("project", "entity", "business") if found.get(d)), None)
    about = [model.dimensions[d]["label"] for d in group]
    return {"widget": widget_id, "row": name, "title": name, "slice": place or filters.get("project")
            or filters.get("company") or figures.GROUP,
            "where": f"{w['title']} · by {', '.join(about).lower()}", "lines": lines, "total": result["row_total"]}
