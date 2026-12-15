"""Compile a KPI request into SQL, run it, and drill to the rows behind a figure.

A request names catalogue measures, dimensions, filters and a period. The compiler applies
the finance rules: a flow needs its period, a balance is as of the load date, a month-end
balance must be grouped by month. The model never writes this SQL.
"""

import re
from datetime import date, timedelta
from decimal import Decimal
from functools import lru_cache
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.db import all_rows, previous_publication
from app.domain import model_for
from app.errors import ServiceError
from app.query import execute_query

PERIODS = {
    "this_month": "This month", "last_month": "Last month", "this_quarter": "This quarter",
    "last_quarter": "Last quarter", "year_to_date": "Year to date",
    "last_12_months": "Last 12 months", "next_13_weeks": "Next 13 weeks", "all": "All time",
}
SIGNOFF_LABELS = {
    "certified": "Certified",
    "reconciled": "Reconciled, awaiting finance sign-off",
    "draft": "Definition proposed, not yet agreed",
    "projection": "Projection from open items",
    "under_review": "Under review",
}


class MetricRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    measures: list[str] = Field(min_length=1, max_length=6)
    group_by: list[str] = Field(default_factory=list, max_length=3)
    filters: dict[str, str | list[str]] = Field(default_factory=dict)
    period: str | None = None
    date_from: date | None = None
    date_to: date | None = None
    sort: Literal["value_desc", "value_asc", "dimension"] | None = None
    limit: int | None = Field(None, ge=1, le=1000)


def invalid(message):
    raise ServiceError("invalid_request", message, 422)


def month_start(day):
    return date(day.year, day.month, 1)


def add_months(day, months):
    index = day.year * 12 + day.month - 1 + months
    return date(index // 12, index % 12 + 1, 1)


CALENDAR = re.compile(r"^(?P<year>20\d{2})(?:-Q(?P<quarter>[1-4])|-(?P<month>0[1-9]|1[0-2]))?$")
MONTH_NAMES = ("January", "February", "March", "April", "May", "June", "July", "August",
               "September", "October", "November", "December")
# Forward-looking periods belong to the figure, not to the page's choice of time.
FIXED_PERIODS = {"next_13_weeks"}
COMPARE_MODES = {"previous_period": "Previous period", "previous_year": "Same period last year",
                 "previous_load": "Same period on the previous load"}


def is_period(period):
    """A relative preset (this_quarter) or a calendar period: 2026, 2026-Q3 or 2026-10."""
    return period in PERIODS or bool(CALENDAR.match(str(period or "")))


def calendar_range(period):
    """The full calendar span of 2026, 2026-Q3 or 2026-10."""
    match = CALENDAR.match(period)
    year = int(match["year"])
    if match["quarter"]:
        start = date(year, (int(match["quarter"]) - 1) * 3 + 1, 1)
        return start, add_months(start, 3) - timedelta(days=1)
    if match["month"]:
        start = date(year, int(match["month"]), 1)
        return start, add_months(start, 1) - timedelta(days=1)
    return date(year, 1, 1), date(year, 12, 31)


def resolve_period(period, as_of):
    """A named period relative to the load's as-of date. Returns (from, to); either may be None.

    A calendar period that has started ends on the as-of date at the latest: November on the
    17 November load is 1 to 17 November, as 'this month' is.
    """
    if period in (None, "", "all"):
        return None, None
    if not is_period(period):
        invalid(f"Unknown period {period}.")
    if period not in PERIODS:
        start, end = calendar_range(period)
        return start, (min(end, as_of) if start <= as_of else end)
    first = month_start(as_of)
    quarter = date(as_of.year, (as_of.month - 1) // 3 * 3 + 1, 1)
    return {
        "this_month": (first, as_of),
        "last_month": (add_months(first, -1), first - timedelta(days=1)),
        "this_quarter": (quarter, as_of),
        "last_quarter": (add_months(quarter, -3), quarter - timedelta(days=1)),
        "year_to_date": (date(as_of.year, 1, 1), as_of),
        "last_12_months": (add_months(first, -11), as_of),
        "next_13_weeks": (as_of, as_of + timedelta(days=91)),
    }[period]


def period_label(period, as_of=None):
    """'This quarter', '2026', 'Q3 2026', 'October 2026'; 'to date' when the load cuts it short."""
    if not period:
        return None
    if period in PERIODS:
        return PERIODS[period]
    match = CALENDAR.match(str(period))
    if not match:
        return str(period)
    if match["quarter"]:
        label = f"Q{match['quarter']} {match['year']}"
    elif match["month"]:
        label = f"{MONTH_NAMES[int(match['month']) - 1]} {match['year']}"
    else:
        label = match["year"]
    if as_of:
        start, end = calendar_range(period)
        if start <= as_of < end:
            label += " to date"
    return label


def period_step(period):
    """How far back the previous period lies, in months, for a period of this kind."""
    if not period:
        return None
    if period in ("this_month", "last_month"):
        return 1
    if period in ("this_quarter", "last_quarter"):
        return 3
    if period in ("year_to_date", "last_12_months"):
        return 12
    match = CALENDAR.match(str(period))
    if match:
        return 3 if match["quarter"] else 1 if match["month"] else 12
    return None


def shift_months(day, months):
    """The same day of the month, months earlier or later. A month end stays a month end."""
    first = add_months(month_start(day), months)
    last = add_months(first, 1) - timedelta(days=1)
    if day == add_months(month_start(day), 1) - timedelta(days=1):
        return last
    return first.replace(day=min(day.day, last.day))


def previous_range(start, end, step=None, mode=None):
    """The range a flow is compared with: a year back, a calendar step back, or the equal
    number of days immediately before."""
    if mode == "previous_year":
        return shift_months(start, -12), shift_months(end, -12)
    if step:
        return shift_months(start, -step), shift_months(end, -step)
    length = (end - start).days + 1
    return start - timedelta(days=length), start - timedelta(days=1)


def range_label(start, end):
    """'Oct 2026', '1–17 Oct 2026', 'Q3 2026', '2025', '1 Jan – 17 Nov 2025'."""
    month_end = add_months(month_start(end), 1) - timedelta(days=1)
    if start.day == 1 and end == month_end:
        if (start.year, start.month) == (end.year, end.month):
            return f"{start:%b %Y}"
        if start.month == 1 and end.month == 12 and start.year == end.year:
            return str(start.year)
        if start.year == end.year and start.month % 3 == 1 and end.month == start.month + 2:
            return f"Q{(start.month - 1) // 3 + 1} {start.year}"
    if (start.year, start.month) == (end.year, end.month):
        return f"{start.day}–{end:%-d %b %Y}"
    if start.year == end.year:
        return f"{start:%-d %b} – {end:%-d %b %Y}"
    return f"{start:%-d %b %Y} – {end:%-d %b %Y}"


def dates_for(request, page_filters, as_of):
    if request.period:
        return resolve_period(request.period, as_of)
    if request.date_from or request.date_to:
        return request.date_from, request.date_to
    page = page_filters or {}
    if page.get("period"):
        return resolve_period(page["period"], as_of)
    parse = lambda v: date.fromisoformat(str(v)) if v else None  # noqa: E731
    return parse(page.get("date_from")), parse(page.get("date_to"))


def measure_format(measure):
    unit = measure.get("unit", "AED")
    return "money" if unit == "AED" else "percent" if unit == "%" else "number"


def expression_columns(model, measure):
    columns = model.columns(measure["view"])
    text = " ".join([measure["expression"], measure.get("where", "")])
    return sorted(f"{measure['view']}.{c}" for c in columns if re.search(rf"\b{c}\b", text))


WHERE = "where."
SCOPE_DIMENSIONS = ("business", "entity", "project")


def page_where(model, page_filters):
    """The page's dimension filters ('where.customer_segment': 'Investor') as {dimension: values}."""
    result = {}
    for key, value in (page_filters or {}).items():
        if not key.startswith(WHERE) or value in (None, "", []):
            continue
        dimension = key[len(WHERE):]
        if dimension not in model.dimensions:
            invalid(f"{dimension} is not a known dimension.")
        if model.dimensions[dimension].get("time"):
            invalid(f"Choose a period instead of filtering by {model.dimensions[dimension]['label'].lower()}.")
        result[dimension] = [str(v) for v in value] if isinstance(value, list) else [str(value)]
    return result


def view_scope(model, view, page_filters):
    """Business, entity and project filters for one view. A view with no project column (VAT
    returns, period close) is held by legal entity: a project filter does not narrow it."""
    return {k: v for k, v in (page_filters or {}).items()
            if k in SCOPE_DIMENSIONS and v
            and (k != "project" or model.dimension_column(view, "project"))}


def month_end(day):
    return add_months(month_start(day), 1) - timedelta(days=1)


def restated_on(model, request, page_filters, date_to, as_of):
    """The month end a request's balances are read at, or None for the load date.

    A balance with a month-end history (cash, from v_cash_monthly) follows a period that ends
    on a month end before the load date: cash for Q3 is cash on 30 September. A period that
    ends on the load date, or mid-month, leaves balances as of the load date. Every balance in
    the request must have a history that carries every dimension the request uses, so one
    dataset never mixes two as-of dates.
    """
    if not date_to or date_to >= as_of or date_to != month_end(date_to) \
            or "month" in request.group_by:
        return None
    balances = [model.measures[m] for m in request.measures
                if model.measures[m]["kind"] == "balance"]
    if not balances or not all(b.get("month_end") in model.measures for b in balances):
        return None
    used = [*request.group_by, *request.filters, *page_where(model, page_filters)]
    for balance in balances:
        history = model.measures[balance["month_end"]]["view"]
        if not all(model.dimension_column(history, d) for d in used):
            return None
    return date_to


def unapplied(model, measures, page_filters):
    """Page filters that do not narrow these measures, as dimension labels."""
    views = {model.measures[m]["view"] for m in measures}
    chosen = [k for k in SCOPE_DIMENSIONS if (page_filters or {}).get(k)]
    chosen += list(page_where(model, page_filters))
    return [model.dimensions[d]["label"] for d in chosen
            if not all(model.dimension_column(v, d) for v in views)]


def compile_request(model, request, page_filters, as_of):
    """Return one compiled SELECT per group of measures that share a view and conditions."""
    for measure_id in request.measures:
        if measure_id not in model.measures:
            invalid(f"{measure_id} is not in the KPI catalogue.")
    for dimension in list(request.group_by) + list(request.filters):
        if dimension not in model.dimensions:
            invalid(f"{dimension} is not a known dimension.")
    where_filters = page_where(model, page_filters)
    date_from, date_to = dates_for(request, page_filters, as_of)
    at = restated_on(model, request, page_filters, date_to, as_of)
    # Cash by month is its month-end history over the period, not a load-date balance.
    by_month = "month" in request.group_by
    groups = {}
    for measure_id in request.measures:
        measure = model.measures[measure_id]
        if measure["kind"] == "balance" and (at or by_month) \
                and measure.get("month_end") in model.measures:
            # Read from the month-end history, under the balance's own name and label.
            history = model.measures[measure["month_end"]]
            measure = dict(history, id=measure_id, label=measure["label"],
                           kind="balance" if at else "series",
                           good=measure.get("good", "up"), unit=measure.get("unit", "AED"),
                           history=history["id"])
        key = (measure["view"], measure.get("where", ""), measure.get("date_column", ""),
               measure["kind"] == "balance")
        groups.setdefault(key, []).append(measure)
    compiled = []
    for (view, where, date_column, is_balance), measures in groups.items():
        info = model.views[view]
        params, conditions, select, group, meta = {}, [], [], [], {}
        if where:
            conditions.append(f"({where})")
        for dimension in request.group_by:
            column = model.dimension_column(view, dimension)
            if not column:
                invalid(f"{measures[0]['label']} cannot be broken down by "
                        f"{model.dimensions[dimension]['label'].lower()}.")
            select.append(f"{column} AS {dimension}" if column != dimension else column)
            group.append(column)
            role = info["columns"][column]["role"]
            meta[dimension] = {
                "label": model.dimensions[dimension]["label"], "unit": None, "numeric": False,
                "quantity": False, "format": "date" if role == "date" else "text",
                "grain": "aggregate", "semantic_role": "dimension", "dimension": dimension,
                "source_columns": [f"{view}.{column}"], "kind": None, "metric_id": None,
            }
        for dimension, value in request.filters.items():
            column = model.dimension_column(view, dimension)
            if not column:
                invalid(f"{measures[0]['label']} cannot be filtered by "
                        f"{model.dimensions[dimension]['label'].lower()}.")
            if info["columns"][column]["role"] == "date":
                column = f"CAST({column} AS text)"
            values = value if isinstance(value, list) else [value]
            if not values:
                invalid("A filter needs at least one value.")
            names = []
            for index, item in enumerate(values):
                name = f"f_{dimension}_{index}"
                params[name] = str(item)
                names.append(f":{name}")
            conditions.append(f"{column} = {names[0]}" if len(names) == 1
                              else f"{column} IN ({', '.join(names)})")
        # The page's dimension filters narrow every figure whose view carries the dimension.
        # A figure's own filter on the same dimension wins.
        for dimension, values in where_filters.items():
            column = model.dimension_column(view, dimension)
            if not column or dimension in request.filters:
                continue
            names = []
            for index, item in enumerate(values):
                name = f"w_{dimension}_{index}"
                params[name] = item
                names.append(f":{name}")
            conditions.append(f"{column} = {names[0]}" if len(names) == 1
                              else f"{column} IN ({', '.join(names)})")
        months = request.filters.get("month")
        one_month = isinstance(months, str) or (isinstance(months, list) and len(months) == 1)
        for measure in measures:
            if measure["kind"] == "series" and "month" not in request.group_by \
                    and not one_month:
                invalid(f"{measure['label']} is a month-end balance and cannot be added across "
                        "months. Break it down by month.")
            select.append(f"{measure['expression']} AS {measure['id'].lower()}")
            meta[measure["id"].lower()] = {
                "label": measure["label"], "unit": measure.get("unit", "AED"), "numeric": True,
                "quantity": True, "format": measure_format(measure), "grain": "aggregate",
                "semantic_role": "measure", "kind": measure["kind"], "metric_id": measure["id"],
                "measure_id": measure["id"], "good": measure.get("good", "up"),
                "source_columns": expression_columns(model, measure),
            }
        column = date_column or info.get("date_column")
        restated = is_balance and any(m.get("history") for m in measures)
        if restated:
            conditions.append(f"{column} = CAST(:as_at_month AS date)")
            params["as_at_month"] = month_start(at).isoformat()
        if not is_balance and column:
            if date_from:
                conditions.append(f"{column} >= CAST(:date_from AS date)")
                params["date_from"] = date_from.isoformat()
            if date_to:
                conditions.append(f"{column} <= CAST(:date_to AS date)")
                params["date_to"] = date_to.isoformat()
        where = " AND ".join(conditions)
        sql = f"SELECT {', '.join(select)} FROM analytics.{view}"
        if where:
            sql += " WHERE " + where
        limit = None
        if group:
            sql += " GROUP BY " + ", ".join(group)
            timed = any(model.dimensions[d].get("time") for d in request.group_by)
            first_measure = measures[0]["id"].lower()
            if request.sort == "value_asc":
                sql += f" ORDER BY {first_measure} ASC NULLS LAST"
            elif request.sort == "value_desc" or (request.sort is None and not timed):
                sql += f" ORDER BY {first_measure} DESC NULLS LAST"
            else:
                sql += " ORDER BY " + ", ".join(group)
            limit = request.limit or 500
            sql += f" LIMIT {limit + 1}"
        compiled.append({"sql": sql, "params": params, "meta": meta, "view": view,
                         "where": where, "limit": limit,
                         "measures": [m["id"] for m in measures],
                         "history": {m["id"]: m["history"] for m in measures
                                     if m.get("history")},
                         "as_at": at.isoformat() if restated else None})
    return compiled, (date_from, date_to)


def route_of(model, request):
    """Certified: one catalogue KPI with at most a filter. Composed: a new cut of measures."""
    return "certified" if len(request.measures) == 1 and not request.group_by else "composed"


def run_request(pub, request, page_filters=None, job_id=None, model=None, scope=None):
    """Run a KPI request and return one dataset, merging views on the dimension values. It is
    read with the rows every domain of its measures is open on for the current actor; `scope`
    can only narrow them."""
    from app.modules.figures.domains import domains_of_measures, reading_scope

    model = model or model_for(pub["semantic_version"])
    if isinstance(request, dict):
        request = MetricRequest.model_validate(request)
    compiled, (date_from, date_to) = compile_request(model, request, page_filters, pub["as_of"])
    # After compiling: an unknown measure is an invalid request, not a closed one.
    domains = domains_of_measures(request.measures)
    scope = reading_scope(domains, scope)
    route = route_of(model, request)
    parts = [execute_query(c["sql"], c["params"], pub, view_scope(model, c["view"], page_filters),
                           job_id, metadata=c["meta"], route=route, scope=scope, domains=domains)
             for c in compiled]
    for part, query in zip(parts, compiled, strict=True):
        if query["limit"] is not None and len(part["rows"]) > query["limit"]:
            part["rows"], part["truncated"] = part["rows"][:query["limit"]], True
    dimensions = list(request.group_by)
    names = [m.lower() for m in request.measures]
    merged, order = {}, []
    for part in parts:
        for row in part["rows"]:
            key = tuple(row.get(d) for d in dimensions)
            if key not in merged:
                merged[key] = {d: row.get(d) for d in dimensions}
                order.append(key)
            merged[key].update({k: v for k, v in row.items() if k not in dimensions})
    rows = [dict({n: None for n in names}, **merged[key]) for key in order]
    if dimensions:
        if model.dimensions[dimensions[0]].get("time") and request.sort is None:
            rows.sort(key=lambda r: tuple(str(r[d]) for d in dimensions))
        ranks = {d: {v: i for i, v in enumerate(model.dimensions[d]["order"])}
                 for d in dimensions if model.dimensions[d].get("order")}
        if ranks:
            # Declared orders (ageing buckets, statement lines) hold within the first dimension.
            seen = {}
            for row in rows:
                seen.setdefault(row[dimensions[0]], len(seen))
            rows.sort(key=lambda r: tuple(
                ranks[d].get(r[d], len(ranks[d])) if d in ranks else seen[r[d]]
                for d in dimensions if d in ranks or d == dimensions[0]))
    metadata = {}
    for part in parts:
        metadata.update(part["column_metadata"])
    states = measure_states(pub)
    for measure_id in request.measures:
        metadata[measure_id.lower()]["signoff"] = states[measure_id]
    first = parts[0]
    as_at = next((c["as_at"] for c in compiled if c["as_at"]), None)
    return {
        "columns": dimensions + names, "rows": rows,
        "column_metadata": {c: metadata[c] for c in dimensions + names},
        "query_id": first["query_id"], "query_ids": [p["query_id"] for p in parts],
        "executed_queries": [p["executed_query"] for p in parts],
        "source_references": first["source_references"],
        "calculation_basis": first["calculation_basis"],
        "semantic_version": pub["semantic_version"], "route": route,
        "row_count": len(rows), "truncated": any(p["truncated"] for p in parts),
        "units": sorted({m["unit"] for m in metadata.values() if m.get("unit")}),
        "unit_column": None,
        "request": request.model_dump(mode="json", exclude_none=True),
        "period": period_of(request, page_filters, date_from, date_to, pub["as_of"]),
        "not_filtered_by": unapplied(model, request.measures, page_filters),
        # Balances are as of the load date, or the month end they were restated to.
        "as_of": as_at or str(pub["as_of"]),
        "as_at": as_at,
    }


def period_of(request, page_filters, date_from, date_to, as_of):
    """The dates a request ran over, with the name of the period they came from."""
    page = page_filters or {}
    preset = request.period or (None if request.date_from or request.date_to else page.get("period"))
    label = period_label(preset, as_of)
    if not label and (date_from or date_to):
        label = range_label(date_from or date_to, date_to or as_of) if date_from else None
    return {"preset": preset, "label": label,
            "date_from": date_from.isoformat() if date_from else None,
            "date_to": date_to.isoformat() if date_to else None}


@lru_cache(maxsize=32)
def _review_flags(batch_id):
    flags = {}
    for row in all_rows(
            "SELECT label,measures FROM ops.control_results WHERE batch_id=:b AND status='fail'",
            {"b": batch_id}):
        for measure in row["measures"]:
            flags.setdefault(measure, []).append("Control failed: " + row["label"])
    for row in all_rows(
            "SELECT detail,measures FROM ops.watch_items WHERE batch_id=:b AND status='open'",
            {"b": batch_id}):
        for measure in row["measures"]:
            flags.setdefault(measure, []).append("Watch: " + row["detail"])
    return flags


def clear_review_cache():
    _review_flags.cache_clear()


@lru_cache(maxsize=32)
def _meanings(semantic_version):
    """What each KPI of a version means, without what may change and leave it the same KPI."""
    return {k: {f: v for f, v in m.items() if f not in ("signoff", "owner", "label")}
            for k, m in model_for(semantic_version).measures.items()}


def signed_off(pub):
    """The KPIs finance has signed off in Admin. A sign-off is of a meaning: it lapses when the
    KPI's definition is no longer the one that was signed."""
    rows = all_rows("""SELECT s.kpi, p.semantic_version FROM di.admin_kpi_signoffs s
        JOIN ops.publications p ON p.id::text=s.load_id WHERE s.withdrawn_at IS NULL""")
    now = _meanings(pub["semantic_version"]) if rows else {}
    return {r["kpi"] for r in rows if r["kpi"] in now and (
        r["semantic_version"] == pub["semantic_version"]
        or _meanings(r["semantic_version"]).get(r["kpi"]) == now[r["kpi"]])}


def measure_states(pub):
    """Sign-off state of every KPI on this load: under review when it does not reconcile, else
    certified once finance has signed it off, else its own state."""
    model = model_for(pub["semantic_version"])
    flags, signed = _review_flags(str(pub["batch_id"])), signed_off(pub)
    states = {}
    for measure_id, measure in model.measures.items():
        reasons = flags.get(measure_id, [])
        state = ("under_review" if reasons else "certified" if measure_id in signed
                 else measure.get("signoff", "reconciled"))
        states[measure_id] = {"state": state, "label": SIGNOFF_LABELS[state], "reasons": reasons,
                              "owner": measure["owner"],
                              "reconciles_to": measure["reconciles_to"]}
    return states


def scalar(dataset, measure_id):
    rows = dataset["rows"]
    return rows[0].get(measure_id.lower()) if rows else None


def measure_value(pub, measure_id, filters=None, page_filters=None, period=None,
                  date_from=None, date_to=None, job_id=None, scope=None):
    """One figure, as a (value, dataset) pair."""
    dataset = run_request(pub, MetricRequest(
        measures=[measure_id], filters=filters or {}, period=period,
        date_from=date_from, date_to=date_to), page_filters, job_id, scope=scope)
    return scalar(dataset, measure_id), dataset


def comparison(pub, measure_id, value, dataset, filters, page_filters, job_id=None):
    """Flows compare with the period before (a calendar step back for a month, quarter or year;
    a year back when the page asks). A balance read at a month end compares with the balance
    at the end of that earlier period. Other balances, and anything on the page's request,
    compare with the previous load."""
    model = model_for(pub["semantic_version"])
    measure = model.measures[measure_id]
    start, end = dataset["period"]["date_from"], dataset["period"]["date_to"]
    mode = (page_filters or {}).get("compare")
    try:
        if measure["kind"] == "balance" and dataset.get("as_at") and start \
                and mode != "previous_load":
            start, end = date.fromisoformat(start), date.fromisoformat(end)
            step = period_step(dataset["period"].get("preset"))
            _, prior_end = previous_range(start, end, step, mode)
            before, earlier = measure_value(pub, measure_id, filters, page_filters,
                                            date_to=prior_end, job_id=job_id)
            if not earlier["as_at"]:
                return None
            kind = "prior_year" if mode == "previous_year" else "prior_period"
            label = f"{prior_end:%-d %b %Y}"
        elif measure["kind"] == "flow" and start and end and mode != "previous_load":
            start, end = date.fromisoformat(start), date.fromisoformat(end)
            step = period_step(dataset["period"].get("preset"))
            prior_start, prior_end = previous_range(start, end, step, mode)
            before, _ = measure_value(pub, measure_id, filters, page_filters,
                                      date_from=prior_start, date_to=prior_end, job_id=job_id)
            kind = "prior_year" if mode == "previous_year" else "prior_period"
            label = range_label(prior_start, prior_end)
        elif measure["kind"] in ("balance", "flow"):
            earlier = previous_publication(pub)
            if not earlier:
                return None
            before, _ = measure_value(earlier, measure_id, filters, page_filters,
                                      date_from=start and date.fromisoformat(start),
                                      date_to=end and date.fromisoformat(end), job_id=job_id)
            kind, label = "prior_load", f"load of {earlier['as_of']:%-d %b}"
        else:
            return None
    except ServiceError:
        return None
    if value is None or before is None:
        return None
    delta = Decimal(str(value)) - Decimal(str(before))
    good = measure.get("good", "up")
    favourable = None if good == "none" or delta == 0 else (delta > 0) == (good == "up")
    percent = None
    if measure.get("unit", "AED") != "%" and Decimal(str(before)) != 0:
        percent = float(round(delta / abs(Decimal(str(before))) * 100, 1))
    return {"kind": kind, "label": label, "value": before, "delta": str(delta),
            "delta_pct": percent, "favourable": favourable}


def drill(pub, measure_id, filters=None, page_filters=None, period=None, date_from=None,
          date_to=None, breakdown=None, limit=50, offset=0, job_id=None, scope=None):
    """The figure, an optional breakdown by one dimension, and the rows behind it. The rows need
    every domain of the view they come from, as well as the figure's own: scheduled receipts is
    a cash figure whose rows are customers' instalments. Where only the rows are closed, the
    figure is answered with `rows_closed` and none of them; a download is refused."""
    from app.modules.figures.domains import (
        domains_of_measures,
        domains_of_views,
        minimum_level,
        reading_scope,
    )

    model = model_for(pub["semantic_version"])
    if measure_id not in model.measures:
        invalid(f"{measure_id} is not in the KPI catalogue.")
    filters = dict(filters or {})
    base = MetricRequest(measures=[measure_id], filters=filters, period=period,
                         date_from=date_from, date_to=date_to)
    compiled, _ = compile_request(model, base, page_filters, pub["as_of"])
    # A balance read at a month end lists the rows of its month-end history.
    history = compiled[0]["history"].get(measure_id)
    measure = model.measures[history or measure_id]
    view = measure["view"]
    total = run_request(pub, base, page_filters, job_id, model, scope=scope)
    parts = None
    if breakdown:
        parts = run_request(pub, base.model_copy(update={
            "group_by": [breakdown], "limit": 200}), page_filters, job_id, model, scope=scope)
    conditions = [c for c in [compiled[0]["where"], f"({measure['drill_where']})"
                              if measure.get("drill_where") else ""] if c]
    where = " WHERE " + " AND ".join(conditions) if conditions else ""
    columns = measure["drill_columns"]
    info = model.columns(view)
    meta = {c: {"label": info[c]["label"], "unit": info[c]["unit"], "numeric": info[c]["numeric"],
                "quantity": info[c]["role"] in ("flow", "balance", "series"),
                "format": "money" if info[c]["unit"] == "AED" else "date"
                if info[c]["role"] == "date" else "number" if info[c]["numeric"] else "text",
                "grain": "row", "semantic_role": info[c]["role"], "kind": None,
                "metric_id": None, "source_columns": [f"{view}.{c}"]} for c in columns}
    scope_filters = view_scope(model, view, page_filters)
    params = dict(compiled[0]["params"])
    row_domains = tuple(dict.fromkeys(domains_of_measures([measure_id]) + domains_of_views([view])))
    closed = False
    try:
        reading_scope(row_domains, scope)
    except ServiceError:
        if minimum_level() == "export":
            raise
        closed = True
    if closed:
        rows, row_total = closed_dataset(pub, model, columns, meta), 0
    else:
        row_total = execute_query(
            f"SELECT COUNT(*) AS row_total FROM analytics.{view}{where}", params, pub,
            scope_filters, job_id, metadata={"row_total": {
                "label": "Rows", "unit": None, "numeric": True, "quantity": False,
                "format": "number", "grain": "aggregate", "semantic_role": "measure",
                "source_columns": []}},
            route="certified", scope=scope, domains=row_domains)["rows"][0]["row_total"]
        rows = execute_query(
            f"SELECT {', '.join(columns)} FROM analytics.{view}{where} "
            f"ORDER BY {measure['drill_order']} DESC NULLS LAST, {', '.join(columns)} "
            f"LIMIT {int(limit)} OFFSET {int(offset)}",
            params, pub, scope_filters, job_id, metadata=meta, route="certified", scope=scope,
            domains=row_domains)
    used = set(filters) | set(page_where(model, page_filters))
    return {
        "measure": describe_measure(model, measure_id, measure_states(pub)[measure_id]),
        "value": scalar(total, measure_id), "total": total, "breakdown": parts,
        "breakdown_dimension": breakdown,
        "rows": rows, "row_total": row_total, "rows_closed": closed, "limit": limit,
        "offset": offset, "filters": filters,
        "dimensions": [{"id": d, "label": model.dimensions[d]["label"]}
                       for d in model.measure_dimensions(measure["id"]) if d not in used
                       and not (history and model.dimensions[d].get("time"))],
        "drill_path": [d for d in model.measures[measure_id].get("drill_path", [])
                       if d not in used and model.dimension_column(view, d)],
        "period": total["period"], "as_of": total["as_of"], "as_at": total["as_at"],
    }


def closed_dataset(pub, model, columns, metadata):
    """The shape of a dataset the actor may not read: its columns, and no rows."""
    return {"columns": list(columns), "rows": [], "column_metadata": metadata,
            "query_id": None, "query_ids": [], "executed_queries": [], "source_references": None,
            "calculation_basis": None, "semantic_version": pub["semantic_version"],
            "route": "certified", "row_count": 0, "truncated": False,
            "units": [], "unit_column": None, "closed": True,
            "as_of": str(pub["as_of"]), "as_at": None}


def describe_measure(model, measure_id, state=None):
    measure = model.measures[measure_id]
    view = model.views[measure["view"]]
    return {
        "id": measure_id, "label": measure["label"], "definition": measure["definition"],
        "formula": measure["formula"], "expression": measure["expression"],
        "kind": measure["kind"], "unit": measure.get("unit", "AED"),
        "format": measure_format(measure), "good": measure.get("good", "up"),
        "owner": measure["owner"], "reconciles_to": measure["reconciles_to"],
        "view": measure["view"], "view_label": view["label"], "grain": view["grain"],
        "source_system": "ERP and finance system extracts",
        "dimensions": [{"id": d, "label": model.dimensions[d]["label"]}
                       for d in model.measure_dimensions(measure_id)],
        "drill_path": measure.get("drill_path", []), "signoff": state,
    }
