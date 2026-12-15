"""From the compiler's datasets to the app's WidgetData shapes (web/src/features/data/types.ts):
bar, line, columns, table, list and checklist (kpi is a Figure, built by the service).

Every number is the compiler's, passed through unchanged; nothing is summed or derived in the
browser. Where the app needs a derived number the engine sends it.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from datetime import date
from decimal import Decimal

from app.domain import model_for
from app.errors import ServiceError
from app.platform.errors import DataError
from app.semantic_model import previous_range, run_request

TONES = ("viz1", "viz2", "viz3", "viz4")
FORMATS = {"aed": "aed", "pct": "pct", "days": "days", "count": "count"}
ISO_DAY = re.compile(r"\d{4}-\d{2}-\d{2}")
SELECTABLE = ("project", "business", "entity")


def num(value):
    """A measure as a JSON number. The compiler sends an exact amount as text; the app's types say
    number, and two decimals survive as a double far beyond any amount here."""
    if value is None or isinstance(value, (int, float)):
        return value
    value = Decimal(str(value))
    return int(value) if value == value.to_integral_value() and abs(value) < 2 ** 53 \
        else float(value)


def label(value, dimension: str = "") -> str:
    """How a group reads: the compiler sends a month, a quarter or a week as its first day."""
    if value is None:
        return f"No {dimension.replace('_', ' ')}".strip()   # an invoice on no project: say so
    day = as_day(value)
    if day is None:
        return str(value)
    if dimension == "quarter":
        return f"Q{(day.month + 2) // 3} {day.year}"
    if dimension == "due_week":
        return f"{day.day} {day:%b %Y}"
    return f"{day:%b %Y}"


def as_day(value) -> date | None:
    if isinstance(value, date):
        return value
    if isinstance(value, str) and ISO_DAY.fullmatch(value):
        return date.fromisoformat(value)
    return None


def unit(model, measure_id: str) -> str:
    raw = model.measures[measure_id].get("unit", "AED")
    return {"AED": "aed", "%": "pct", "days": "days"}.get(raw, "count")


def dataset(pub, element: Mapping, page: Mapping, extra_group=()) -> dict:
    request = {"measures": list(element["measures"]),
               "group_by": [*element.get("group_by", []), *extra_group],
               "filters": dict(element.get("filters") or {})}
    for key in ("sort", "limit"):
        if element.get(key):
            request[key] = element[key]
    if element.get("period") and not page.get("period"):
        request["period"] = element["period"]
    try:
        return run_request(pub, request, dict(page))
    except DataError:
        raise
    except ServiceError as error:
        raise DataError("invalid" if error.status_code < 500 else "data_unavailable", error.message) from error


def last_year(pub, element: Mapping, page: Mapping, data: Mapping) -> dict:
    """The same bars over the same dates a year earlier, by label; empty for a balance (it has
    no earlier date to be read at) or a request with no dates."""
    start, end = data["period"]["date_from"], data["period"]["date_to"]
    model = model_for(pub["semantic_version"])
    measure = element["measures"][0]
    if model.measures[measure]["kind"] != "flow" or not (start and end):
        return {}
    start, end = previous_range(date.fromisoformat(start), date.fromisoformat(end), None,
                                "previous_year")
    cut = {k: v for k, v in page.items() if k not in ("period", "date_from", "date_to")}
    try:
        before = run_request(pub, {"measures": [measure], "group_by": element["group_by"],
                                   "filters": dict(element.get("filters") or {}),
                                   "date_from": start, "date_to": end}, cut)
    except DataError:
        raise
    except ServiceError as error:
        raise DataError("invalid" if error.status_code < 500 else "data_unavailable", error.message) from error
    by = element["group_by"][0]
    return {label(r[by], by): num(r[measure.lower()]) for r in before["rows"]}


def render(pub, widget: Mapping, page: Mapping, notes: list[str],
           compare: bool = False) -> dict:
    model = model_for(pub["semantic_version"])
    spec = widget["spec"]
    element = spec["element"]
    kind = widget["type"]
    measures = element["measures"]
    group = element.get("group_by") or []
    notes = [*([element["note"].rstrip(".")] if element.get("note") else []), *notes]
    note = join(notes)
    if kind == "list":
        return list_shape(pub, element, page, note)
    if kind == "checklist":
        return checklist_shape(pub, element, page)
    series = [element["series"]] if element.get("series") else []
    data = dataset(pub, element, page, series)
    rows = data["rows"]
    if data["not_filtered_by"]:
        notes.append("Not narrowed by " + ", ".join(x.lower() for x in data["not_filtered_by"]))
    if data["truncated"]:
        notes.append(f"The first {len(rows)} rows")
    by = group[0] if group else ""
    names = [label(r[by], by) for r in rows] if by else []
    if kind == "bar":
        m = measures[0].lower()
        rows = [r for r in rows if r[m] is not None]
        names = [label(r[by], by) for r in rows]
        earlier = last_year(pub, element, page, data) if compare else {}
        earlier = {k: v for k, v in earlier.items() if k in names and v is not None}
        if earlier:
            notes.append("Muted: the same dates last year")
        note = join(notes)
        out = {"kind": "bar", "unit": unit(model, measures[0]),
               "rows": [{"label": x, "value": num(r[m]),
                         **({"compare": earlier[x]} if x in earlier else {})}
                        for x, r in zip(names, rows, strict=True)],
               "selectable": group[0] in SELECTABLE}
        if note:
            out["note"] = note
        return out
    if kind == "columns":
        m = measures[0].lower()
        return {"kind": "columns", "unit": unit(model, measures[0]),
                "labels": names, "values": [num(r[m]) for r in rows]}
    if kind == "line":
        units = {unit(model, x) for x in measures}
        lines = element.get("line") or []
        # A combo draws its line measure (a ratio); the bars are the table's.
        drawn = [x for x in measures if x in lines] or measures
        return {"kind": "line", "unit": unit(model, drawn[0]) if len(units) > 1 else units.pop(),
                "labels": names,
                "series": [{"name": model.measures[x]["label"],
                            "values": [num(r[x.lower()]) for r in rows],
                            "tone": TONES[i % len(TONES)]} for i, x in enumerate(drawn)]}
    return table_shape(model, element, data, join(notes))


def join(notes: list[str]) -> str | None:
    return ". ".join(notes) + "." if notes else None


def table_shape(model, element: Mapping, data: Mapping, note: str | None) -> dict:
    group = list(element.get("group_by") or [])
    measures = element["measures"]
    rows = data["rows"]
    columns = [{"key": d, "label": model.dimensions[d]["label"]} for d in group]
    if element.get("series"):
        # One column per series value (ageing buckets, account types), in the compiler's order.
        s, m = element["series"], measures[0].lower()
        values = list(dict.fromkeys(label(r[s], s) for r in rows))
        pivot: dict[tuple, dict] = {}
        for r in rows:
            key = tuple(label(r[d], d) for d in group)
            pivot.setdefault(key, {d: label(r[d], d) for d in group})[f"s:{label(r[s], s)}"] = num(r[m])
        fmt = FORMATS[unit(model, measures[0])]
        columns += [{"key": f"s:{v}", "label": v, "align": "end", "format": fmt} for v in values]
        out_rows = [dict({f"s:{v}": None for v in values}, **row) for row in pivot.values()]
    else:
        columns += [{"key": x.lower(), "label": model.measures[x]["label"], "align": "end",
                     "format": FORMATS[unit(model, x)]} for x in measures]
        out_rows = [{**{d: label(r[d], d) for d in group},
                     **{x.lower(): num(r[x.lower()]) for x in measures}} for r in rows]
    key = group[0] if group else measures[0].lower()
    if len(group) > 1:
        # No single column names a row (a customer owes on two projects).
        key = "_key"
        out_rows = [{"_key": " · ".join(str(r[d]) for d in group), **r} for r in out_rows]
    out = {"kind": "table", "columns": columns, "rows": out_rows, "rowKey": key}
    if note:
        out["note"] = note
    return out


def list_shape(pub, element: Mapping, page: Mapping, note: str | None) -> dict:
    data = dataset(pub, element, page)
    m, d = element["measures"][0].lower(), element["group_by"][0]
    items = []
    for r in data["rows"]:
        open_ = (num(r[m]) or 0) > 0
        items.append({"name": label(r[d], d), "state": "Open" if open_ else "Closed",
                      "tone": "amber" if open_ else "green",
                      "note": "Periods open" if open_ else "Every ended month closed"})
    if data["not_filtered_by"]:
        note = join([*([note.rstrip(".")] if note else []),
                     "Not narrowed by " + ", ".join(x.lower() for x in data["not_filtered_by"])])
    out = {"kind": "list", "items": items, "done": sum(1 for i in items if i["state"] == "Closed"),
           "total": len(items)}
    if note:
        out["note"] = note
    return out


def checklist_shape(pub, element: Mapping, page: Mapping) -> dict:
    data = dataset(pub, element, page)
    m = element["measures"][0].lower()
    entity, month = element["group_by"][:2]
    as_of = pub["as_of"]
    last_month = date(as_of.year, as_of.month, 1)
    items = []
    for r in data["rows"]:
        if not num(r[m]):
            continue
        when, due = as_day(r[month]), label(r[month], month)
        late = when is not None and (last_month.year * 12 + last_month.month) - \
            (when.year * 12 + when.month) > 1
        items.append({"id": f"{r[entity]}:{due}", "area": "Month-end close",
                      "title": f"Close {r[entity]} for {due}", "owner": "",
                      "due": due, "state": "late" if late else "open"})
    return {"kind": "checklist", "items": items}


def safe_cell(value):
    """Text a spreadsheet would run as a formula is kept as text."""
    if isinstance(value, str) and value[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + value
    return value


def csv_rows(data: Mapping) -> list[list]:
    """A widget's data as CSV rows, header first."""
    return [[safe_cell(c) for c in row] for row in _csv_rows(data)]


def _csv_rows(data: Mapping) -> list[list]:
    kind = data["kind"]
    if kind == "kpi":
        f = data["figure"]
        return [["slice", "value", "previous"], [f["slice"], f["value"], f["prev"]]]
    if kind == "bar":
        return [["label", "value"], *[[r["label"], r["value"]] for r in data["rows"]]]
    if kind == "line":
        return [["series", *data["labels"]], *[[s["name"], *s["values"]] for s in data["series"]]]
    if kind == "columns":
        return [["label", "value"], *[[x, v] for x, v in zip(data["labels"], data["values"],
                                                             strict=True)]]
    if kind == "table":
        cols = data["columns"]
        return [[c["label"] for c in cols], *[[r.get(c["key"]) for c in cols] for r in data["rows"]]]
    if kind == "list":
        return [["name", "state", "note"], *[[i["name"], i["state"], i.get("note", "")]
                                             for i in data["items"]]]
    return [["item", "owner", "due", "state"], *[[i["title"], i["owner"], i["due"], i["state"]]
                                                 for i in data["items"]]]
