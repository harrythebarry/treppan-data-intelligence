"""One dashboard specification for standard views, templates and dashboards built from a prompt.

A specification is data: sections of tiles and charts, each a KPI request for the compiler.
It holds no SQL, HTML or script. One executor renders all of them on a pinned load.
"""

from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.db import one
from app.domain import model_for
from app.errors import ServiceError
from app.semantic_model import (
    FIXED_PERIODS,
    SCOPE_DIMENSIONS,
    WHERE,
    MetricRequest,
    closed_dataset,
    comparison,
    compile_request,
    describe_measure,
    is_period,
    measure_states,
    measure_value,
    page_where,
    period_label,
    resolve_period,
    run_request,
)

CHART_KINDS = ("bar", "column", "stacked_bar", "line", "area", "donut", "pie", "treemap",
               "waterfall", "combo", "table", "heatmap")
PART_TO_WHOLE = ("donut", "pie", "treemap")


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class TileSpec(Strict):
    measure: str
    label: str | None = Field(None, max_length=80)
    filters: dict[str, str | list[str]] = Field(default_factory=dict)
    period: str | None = None


class ChartSpec(Strict):
    id: str | None = Field(None, max_length=60)
    title: str | None = Field(None, max_length=120)
    kind: Literal[CHART_KINDS]
    measures: list[str] = Field(min_length=1, max_length=4)
    group_by: list[str] = Field(default_factory=list, max_length=3)
    series: str | None = None
    line: list[str] = Field(default_factory=list, max_length=2)
    filters: dict[str, str | list[str]] = Field(default_factory=dict)
    period: str | None = None
    sort: Literal["value_desc", "value_asc", "dimension"] | None = None
    limit: int | None = Field(None, ge=1, le=200)
    note: str | None = Field(None, max_length=240)
    bridge: Literal["cash"] | None = None


class SectionSpec(Strict):
    title: str = Field(max_length=80)
    description: str | None = Field(None, max_length=240)
    tiles: list[TileSpec] = Field(default_factory=list, max_length=8)
    charts: list[ChartSpec] = Field(default_factory=list, max_length=8)


class DashboardSpec(Strict):
    id: str | None = Field(None, max_length=60)
    order: int | None = None
    title: str = Field(max_length=100)
    description: str | None = Field(None, max_length=300)
    default_period: str | None = None
    # The page filters this dashboard offers, as dimension ids. Left out, they are chosen from
    # the figures on it: business, entity and project where they apply, and up to four others.
    filters: list[str] | None = Field(None, max_length=10)
    panels: list[Literal["controls", "watch"]] = Field(default_factory=list)
    sections: list[SectionSpec] = Field(min_length=1, max_length=8)


def check_chart(model, chart):
    """Return a reason this chart cannot be drawn, or None."""
    request = MetricRequest(measures=chart.measures,
                            group_by=chart.group_by + ([chart.series] if chart.series else []),
                            filters=chart.filters, period=chart.period, limit=chart.limit)
    try:
        if chart.period and not is_period(chart.period):
            return f"Unknown period {chart.period}."
        compile_request(model, request, {}, _today())
    except ServiceError as error:
        return error.message
    if chart.kind != "table" and not chart.group_by:
        return "A chart needs a dimension to break the figure down by."
    if chart.kind in PART_TO_WHOLE and (len(chart.measures) != 1 or chart.series
                                        or len(chart.group_by) != 1):
        return "A part-to-whole chart takes one figure and one dimension."
    if chart.kind == "waterfall" and (len(chart.measures) != 1 or len(chart.group_by) != 1):
        return "A waterfall takes one figure and one dimension."
    if chart.kind == "combo" and (len(chart.measures) < 2 or not chart.line
                                  or not set(chart.line) < set(chart.measures)):
        return "A combined chart needs bars and at least one figure drawn as a line."
    if chart.kind in ("line", "area") and not model.dimensions[chart.group_by[0]].get("time"):
        return "A line needs a time dimension such as month."
    if chart.kind != "table" and len(chart.group_by) > 1:
        return "A chart takes one dimension; use series for a second, or a table."
    if chart.series and len(chart.measures) != 1:
        return "A chart split by a series takes one figure."
    if chart.kind == "stacked_bar":
        # Cash already holds free and escrow cash: stacked together, they count twice.
        for measure in chart.measures:
            inside = [m for m in model.measures[measure].get("includes", [])
                      if m in chart.measures]
            if inside:
                return (f"{model.measures[measure]['label']} already includes "
                        + " and ".join(model.measures[m]["label"].lower() for m in inside)
                        + "; stacked, they would be counted twice. Stack only the parts, or "
                          "show the figures side by side.")
    units = {model.measure_unit(m) for m in chart.measures if m not in chart.line}
    if chart.kind not in ("table", "combo") and len(units) > 1:
        return "Figures with different units cannot share one axis."
    return None


def _today():
    from datetime import date

    return date.today()


def check_tile(model, tile):
    """Return a reason this tile cannot be drawn, or None."""
    if tile.measure not in model.measures:
        return f"{tile.measure} is not in the KPI catalogue."
    if tile.period and not is_period(tile.period):
        return f"Unknown period {tile.period}."
    try:
        compile_request(model, MetricRequest(measures=[tile.measure], filters=tile.filters,
                                             period=tile.period), {}, _today())
    except ServiceError as error:
        return error.message
    return None


def validate_spec(model, spec):
    """Drop what cannot be drawn and say why. Returns (clean spec, notes)."""
    notes, sections = [], []
    for section in spec.sections:
        tiles, charts = [], []
        for tile in section.tiles:
            reason = check_tile(model, tile)
            if reason:
                notes.append(f"Left out a figure: {reason}" if tile.measure not in model.measures
                             else f"Left out {model.measures[tile.measure]['label']}: {reason}")
                continue
            tiles.append(tile)
        for chart in section.charts:
            reason = check_chart(model, chart)
            if reason:
                notes.append(f"Left out \"{chart.title or ', '.join(chart.measures)}\": {reason}")
                continue
            charts.append(chart)
        if tiles or charts:
            sections.append(section.model_copy(update={"tiles": tiles, "charts": charts}))
    if not sections:
        raise ServiceError("empty_dashboard",
                           "Nothing in this dashboard could be built from the KPI catalogue.", 422)
    update = {"sections": sections}
    if spec.default_period and not is_period(spec.default_period):
        notes.append(f"Left out the default period {spec.default_period}: it is not a period.")
        update["default_period"] = None
    if spec.filters is not None:
        kept = []
        for dimension in dict.fromkeys(spec.filters):
            if dimension not in model.dimensions or model.dimensions[dimension].get("time"):
                notes.append(f"Left out the {dimension} filter: choose time with the period "
                             "instead." if dimension in model.dimensions
                             else f"Left out the {dimension} filter: it is not a dimension.")
                continue
            kept.append(dimension)
        update["filters"] = kept
    return spec.model_copy(update=update), notes


def template(model, template_id):
    """A standard view or a library template, as a specification."""
    spec = model.starting_spec(template_id)
    if spec is None:
        raise ServiceError("not_found", "Unknown dashboard template.", 404)
    return DashboardSpec.model_validate(spec)


def has_time(filters):
    """The page chose a period or dates, rather than taking the dashboard's default."""
    filters = filters or {}
    return bool(filters.get("period") or filters.get("date_from") or filters.get("date_to"))


def follows_page(period, explicit):
    """An element's own period gives way to a period the page chose, unless it looks ahead."""
    return None if explicit and period not in FIXED_PERIODS else period


def page_filters(spec, filters):
    """Apply the dashboard's default period when the page has not chosen one."""
    filters = {k: v for k, v in (filters or {}).items() if v not in (None, "")}
    if not has_time(filters) and spec.default_period:
        filters["period"] = spec.default_period
    return filters


TREND_MONTHS = 12


def tile_trend(model, pub, tile, filters, dataset, job_id=None):
    """Twelve monthly points for a sparkline, ending with the month the period ends in: the
    flow by month, or the month-end balance where a balance has one. None for a figure with
    no monthly history, such as receivables outstanding."""
    from datetime import date, timedelta

    from app.semantic_model import add_months, month_start

    measure = model.measures[tile.measure]
    if measure["kind"] == "flow" and model.dimension_column(measure["view"], "month"):
        target = tile.measure
    elif measure.get("month_end") in model.measures:
        # A balance with a month-end history of its own draws that history.
        target = measure["month_end"]
    else:
        return None
    end = dataset["period"]["date_to"]
    end = min(date.fromisoformat(end), pub["as_of"]) if end else pub["as_of"]
    start = add_months(month_start(end), -(TREND_MONTHS - 1))
    try:
        series = run_request(pub, MetricRequest(
            measures=[target], group_by=["month"], filters=tile.filters, date_from=start,
            date_to=end, sort="dimension"), filters, job_id, model)
    except ServiceError:
        return None
    name = target.lower()
    points = []
    for row in series["rows"]:
        month = date.fromisoformat(str(row["month"])[:10])
        # A month the period ends inside (November to the 17th) is drawn as unfinished.
        points.append({"month": month.isoformat(), "value": row[name],
                       "complete": add_months(month, 1) - timedelta(days=1) <= end})
    return points


def render_tile(model, pub, tile, filters, states, job_id=None, compare=True):
    """A tile: the figure, its comparison and, for a figure with monthly history, the twelve
    months behind it. `compare=False` leaves out both, for bulk checks."""
    measure = model.measures[tile.measure]
    value, dataset = measure_value(pub, tile.measure, tile.filters, filters, tile.period,
                                   job_id=job_id)
    card = describe_measure(model, tile.measure, states[tile.measure])
    card.update({
        "label": tile.label or measure["label"], "value": value, "scope": "finance_ledger",
        "query_id": dataset["query_id"], "period": dataset["period"], "as_of": dataset["as_of"],
        "as_at": dataset["as_at"],
        "not_filtered_by": dataset["not_filtered_by"],
        "request": {"measures": [tile.measure], "filters": tile.filters, "period": tile.period},
        "spec": tile.model_dump(mode="json", exclude_none=True),
        "compare": comparison(pub, tile.measure, value, dataset, tile.filters, filters, job_id)
        if compare else None,
        "trend": tile_trend(model, pub, tile, filters, dataset, job_id) if compare else None,
    })
    return card


PROJECT_BRIDGE_NOTE = ("Movements only. A project's cash moves through group operating accounts "
                       "as well as its escrow account, so it has no opening or closing balance "
                       "of its own. Remove the project filter to see the full bridge.")
FILTERED_BRIDGE_NOTE = ("Movements only. Opening and closing cash are held by bank account, not "
                        "by {labels}. Remove that filter to see the full bridge.")


def project_scoped(filters, chart):
    from app.modules.figures.domains import domains_of_measures, minimum_level, rows_open
    from app.platform.actor import current_actor

    rows = rows_open(current_actor(), domains_of_measures(chart.measures), minimum_level())
    return bool((filters or {}).get("project") or "project" in chart.filters
                or (rows != "*" and any(g.projects is not None for g in rows)))


def bridge_partial(model, filters, chart):
    """Why a cash bridge can show only its movements, or None when it can show the balances."""
    if project_scoped(filters, chart):
        return PROJECT_BRIDGE_NOTE
    balance_view = model.measures["CASH_BALANCE"]["view"]
    narrowed = list(chart.filters) + list(page_where(model, filters))
    missing = [model.dimensions[d]["label"].lower() for d in dict.fromkeys(narrowed)
               if not model.dimension_column(balance_view, d)]
    return FILTERED_BRIDGE_NOTE.format(labels=" or ".join(missing)) if missing else None


def cash_bridge(pub, dataset, chart, filters, job_id):
    """Opening cash, movement by category, closing cash for the period shown.

    Under a project scope only the movements are shown: bank lines follow the line's project
    while balances follow the account's, so an opening balance would be a residual, not cash.
    The same holds for a filter the bank balances do not carry, such as a cash flow category.
    """
    from datetime import date, timedelta

    dimension, name = chart.group_by[0], chart.measures[0].lower()
    partial = bridge_partial(model_for(pub["semantic_version"]), filters, chart)
    if partial:
        rows = sorted(dataset["rows"], key=lambda r: -Decimal(str(r[name] or 0)))
        dataset["rows"] = [dict(r, bridge_role="movement") for r in rows]
        return bridge_columns(dataset), partial
    start = dataset["period"]["date_from"]
    end = dataset["period"]["date_to"] or str(pub["as_of"])
    # Cash on the load date, less what moved after the period: closing cash on any day.
    balance, _ = measure_value(pub, "CASH_BALANCE", chart.filters, filters, period="all",
                               job_id=job_id)
    after, _ = measure_value(pub, "NET_CASH_MOVEMENT", chart.filters, filters,
                             date_from=date.fromisoformat(end) + timedelta(days=1),
                             date_to=pub["as_of"], job_id=job_id) \
        if date.fromisoformat(end) < pub["as_of"] else (Decimal(0), None)
    closing = Decimal(str(balance or 0)) - Decimal(str(after or 0))
    movement = sum(Decimal(str(r[name] or 0)) for r in dataset["rows"])
    rows = sorted(dataset["rows"], key=lambda r: -Decimal(str(r[name] or 0)))
    def day(value):
        return f"{date.fromisoformat(str(value)):%-d %b %Y}"

    opening_label = "Opening cash" + (f", {day(start)}" if start else "")
    dataset["rows"] = (
        [{dimension: opening_label, name: str(closing - movement), "bridge_role": "opening"}]
        + [dict(r, bridge_role="movement") for r in rows]
        + [{dimension: f"Closing cash, {day(end)}", name: str(closing), "bridge_role": "closing"}])
    return bridge_columns(dataset), None


def bridge_columns(dataset):
    dataset["columns"] = dataset["columns"] + ["bridge_role"]
    dataset["column_metadata"]["bridge_role"] = {
        "label": "Bridge role", "unit": None, "numeric": False, "quantity": False,
        "format": "text", "grain": "aggregate", "semantic_role": "dimension",
        "source_columns": []}
    dataset["row_count"] = len(dataset["rows"])
    return dataset


def chart_title(model, chart):
    labels = [model.measures[m]["label"] for m in chart.measures]
    return chart.title or (" and ".join(labels) + (
        " by " + model.dimensions[chart.group_by[0]]["label"].lower() if chart.group_by else ""))


def render_chart(model, pub, chart, filters, states, index=0, job_id=None):
    group = chart.group_by + ([chart.series] if chart.series else [])
    # A bridge needs every movement, or opening cash would absorb what was cut off.
    limit = 1000 if chart.bridge else chart.limit or (60 if chart.kind == "table" else 40)
    dataset = run_request(pub, MetricRequest(
        measures=chart.measures, group_by=group, filters=chart.filters, period=chart.period,
        sort=chart.sort, limit=limit), filters, job_id, model)
    note = chart.note
    if chart.bridge == "cash":
        dataset, bridge_note = cash_bridge(pub, dataset, chart, filters, job_id)
        note = bridge_note or note
    units = {model.measure_unit(m) for m in chart.measures}
    return {
        "id": chart.id or f"chart_{index}", "title": chart_title(model, chart),
        "kind": chart.kind,
        "x": chart.group_by[0] if chart.group_by else None,
        "y": [m.lower() for m in chart.measures], "series": chart.series,
        "line": [m.lower() for m in chart.line],
        "unit": units.pop() if len(units) == 1 else None, "note": note,
        "requires_unit_selector": False, "data": dataset,
        "period": dataset["period"], "not_filtered_by": dataset["not_filtered_by"],
        "measures": [dict(id=m, label=model.measures[m]["label"],
                          unit=model.measure_unit(m), signoff=states[m]) for m in chart.measures],
        "request": {"measures": chart.measures, "group_by": group, "filters": chart.filters,
                    "period": chart.period, "sort": chart.sort, "limit": chart.limit},
        "drill": drill_info(model, chart),
        "time_grains": time_grains(model, chart),
        "spec": chart.model_dump(mode="json", exclude_none=True),
    }


CLOSED = {"reason": "out_of_scope", "label": "Outside your data access"}


def outside_access(error):
    """The compiler refused a figure because the person's role does not open it."""
    return error.code == "out_of_scope"


def closed_tile(model, tile, states):
    """A tile the person may not see: its name, marked closed, with no figure of any kind."""
    card = describe_measure(model, tile.measure, states[tile.measure])
    card.update({
        "label": tile.label or card["label"], "value": None, "scope": "finance_ledger",
        "closed": CLOSED, "query_id": None, "period": None, "as_of": None, "as_at": None,
        "not_filtered_by": [], "compare": None, "trend": None,
        "request": {"measures": [tile.measure], "filters": tile.filters, "period": tile.period},
        "spec": tile.model_dump(mode="json", exclude_none=True)})
    return card


def closed_chart(model, pub, chart, states, index):
    """The same for a chart: its title and shape, and no rows."""
    group = chart.group_by + ([chart.series] if chart.series else [])
    names = [m.lower() for m in chart.measures]
    metadata = {d: {"label": model.dimensions[d]["label"], "unit": None, "numeric": False,
                    "quantity": False, "format": "text", "grain": "aggregate",
                    "semantic_role": "dimension", "source_columns": []} for d in group}
    metadata.update({m.lower(): {
        "label": model.measures[m]["label"], "unit": model.measure_unit(m), "numeric": True,
        "quantity": True, "format": "number", "grain": "aggregate", "semantic_role": "measure",
        "source_columns": []} for m in chart.measures})
    data = closed_dataset(pub, model, group + names, metadata)
    data.update(period={"preset": None, "label": None, "date_from": None, "date_to": None},
                not_filtered_by=[], request=None)
    units = {model.measure_unit(m) for m in chart.measures}
    return {
        "id": chart.id or f"chart_{index}", "title": chart_title(model, chart),
        "kind": chart.kind, "x": chart.group_by[0] if chart.group_by else None, "y": names,
        "series": chart.series, "line": [m.lower() for m in chart.line],
        "unit": units.pop() if len(units) == 1 else None, "note": CLOSED["label"] + ".",
        "closed": CLOSED, "requires_unit_selector": False, "data": data,
        "period": data["period"], "not_filtered_by": [],
        "measures": [dict(id=m, label=model.measures[m]["label"], unit=model.measure_unit(m),
                          signoff=states[m]) for m in chart.measures],
        "request": {"measures": chart.measures, "group_by": group, "filters": chart.filters,
                    "period": chart.period, "sort": chart.sort, "limit": chart.limit},
        "drill": None, "time_grains": [],
        "spec": chart.model_dump(mode="json", exclude_none=True),
    }


def anything_open(dashboard):
    """Whether a rendered dashboard shows this person any figure at all."""
    return any(not e.get("closed") for s in dashboard["sections"]
               for e in [*s["tiles"], *s["charts"]])


def render(pub, spec, filters=None, job_id=None, compare=True):
    """Run a specification on a load and return what the page draws. A figure outside the
    person's access is drawn closed, by name and with no value, and the rest is answered.

    A period the page chose applies to every figure; a figure's own period applies only while
    the page shows the dashboard's default, and a forward-looking period always applies.
    """
    model = model_for(pub["semantic_version"])
    explicit = has_time(filters)
    filters = page_filters(spec, filters)
    controls = dashboard_controls(model, spec)
    # A filter that narrows none of this dashboard's figures (a project on VAT, which is held
    # by legal entity) is set aside and named, not applied in silence. A filter some figures
    # carry applies to those, even when the page does not list it, as after a drill.
    measures = [element_measures(e) for e in elements(spec)]
    ignored = [{"key": k, "label": model.dimensions[k.removeprefix(WHERE)]["label"], "value": v}
               for k, v in filters.items()
               if (k in SCOPE_DIMENSIONS or k.startswith(WHERE))
               and k.removeprefix(WHERE) in model.dimensions
               and not any(carries(model, m, k.removeprefix(WHERE)) for m in measures
                           if all(x in model.measures for x in m))]
    filters = {k: v for k, v in filters.items() if k not in {i["key"] for i in ignored}}
    states = measure_states(pub)
    sections, index = [], 0
    for section in spec.sections:
        tiles = []
        for tile in section.tiles:
            tile = tile.model_copy(update={"period": follows_page(tile.period, explicit)})
            try:
                tiles.append(render_tile(model, pub, tile, filters, states, job_id, compare))
            except ServiceError as error:
                if not outside_access(error):
                    raise
                tiles.append(closed_tile(model, tile, states))
        charts = []
        for chart in section.charts:
            chart = chart.model_copy(update={"period": follows_page(chart.period, explicit)})
            try:
                charts.append(render_chart(model, pub, chart, filters, states, index, job_id))
            except ServiceError as error:
                if not outside_access(error):
                    raise
                charts.append(closed_chart(model, pub, chart, states, index))
            index += 1
        sections.append({"title": section.title, "description": section.description,
                         "tiles": tiles, "charts": charts})
    start, end = (resolve_period(filters["period"], pub["as_of"]) if filters.get("period")
                  else (filters.get("date_from"), filters.get("date_to")))
    return {
        "id": spec.id, "title": spec.title, "description": spec.description,
        "panels": spec.panels, "sections": sections, "filters": filters,
        "period": {"preset": filters.get("period"),
                   "label": period_label(filters.get("period"), pub["as_of"]),
                   "date_from": str(start) if start else None,
                   "date_to": str(end) if end else None,
                   "chosen": explicit},
        "controls": controls, "ignored_filters": ignored,
        "provenance": provenance(pub, filters),
        "spec": spec.model_dump(mode="json", exclude_none=True),
    }


# ---------------------------------------------------------------- filters, time and drill-down

TIME_GRAINS = ("month", "quarter")


def elements(spec):
    return [e for s in spec.sections for e in list(s.tiles) + list(s.charts)]


def element_measures(element):
    return [element.measure] if isinstance(element, TileSpec) else list(element.measures)


def carries(model, measures, dimension):
    return all(model.dimension_column(model.measures[m]["view"], dimension) for m in measures)


def dashboard_controls(model, spec):
    """The filters and time controls that apply to this dashboard.

    A filter applies to a figure when every measure behind the figure carries its dimension.
    The page offers the filters the specification names; without a list, business, entity and
    project where they apply, and up to four filterable dimensions that most figures carry.
    """
    items = [element_measures(e) for e in elements(spec)]
    items = [m for m in items if all(x in model.measures for x in m)]
    coverage = {d: sum(carries(model, m, d) for m in items) for d in model.dimensions}
    if spec.filters is not None:
        chosen = [d for d in spec.filters if d in model.dimensions]
    else:
        others = [d for d, info in model.dimensions.items()
                  if info.get("filter") and d not in SCOPE_DIMENSIONS
                  and coverage[d] * 2 >= len(items)]
        others.sort(key=lambda d: -coverage[d])
        chosen = list(SCOPE_DIMENSIONS) + others[:4]
    fields = [{"id": d, "key": d if d in SCOPE_DIMENSIONS else WHERE + d,
               "label": model.dimensions[d]["label"], "scope": d in SCOPE_DIMENSIONS,
               "applies_to": coverage[d], "of": len(items)}
              for d in chosen if coverage[d] and not model.dimensions[d].get("time")]
    kinds = {model.measures[x]["kind"] for m in items for x in m}
    dated = any(model.measures[x].get("month_end") for m in items for x in m)
    tiles = [e for e in elements(spec) if isinstance(e, TileSpec)]

    def moves(measure_id):
        measure = model.measures[measure_id]
        return measure["kind"] == "flow" or bool(measure.get("month_end"))

    return {
        "filters": fields,
        "time": {
            # Most balances are as of the load date. Flows, month-ends and cash (which has a
            # month-end history) move with the period.
            "period": bool(kinds & {"flow", "series"}) or dated,
            "compare": any(moves(t.measure) for t in tiles if t.measure in model.measures),
            "default_period": spec.default_period,
            "default_label": period_label(spec.default_period),
            "fixed": sorted({e.period for e in elements(spec) if e.period in FIXED_PERIODS}),
        },
    }


def page_key(model, dimension):
    """How a value of this dimension becomes a page filter: a scope key, a period, or where.*."""
    if not dimension:
        return None
    if dimension in SCOPE_DIMENSIONS:
        return dimension
    if model.dimensions[dimension].get("time"):
        return "period"
    return WHERE + dimension


def suggested_level(model, chart, x, options):
    """One level down: the next level of x's hierarchy, else the measure's drill path."""
    for hierarchy in model.hierarchies:
        levels = hierarchy["levels"]
        if x in levels:
            for level in levels[levels.index(x) + 1:]:
                if level in options:
                    return level
    for measure in chart.measures:
        path = model.measures[measure].get("drill_path", [])
        after = path[path.index(x) + 1:] if x in path else path
        for level in after:
            if level in options:
                return level
    return options[0] if options else None


def drill_info(model, chart):
    """What a click on a point of this chart can do: drill to another dimension in place, or
    filter the page to the value clicked."""
    if not chart.group_by:
        return None
    x = chart.group_by[0]
    fixed = set(chart.filters) | {x} | ({chart.series} if chart.series else set())
    options = [d for d in model.dimensions
               if d not in fixed and carries(model, chart.measures, d)]
    return {
        "dimension": x, "label": model.dimensions[x]["label"],
        "time": bool(model.dimensions[x].get("time")),
        "filter": page_key(model, x), "series_filter": page_key(model, chart.series),
        "suggested": suggested_level(model, chart, x, options),
        "options": [{"id": d, "label": model.dimensions[d]["label"],
                     "time": bool(model.dimensions[d].get("time"))} for d in options],
    }


def time_grains(model, chart):
    """Month or quarter, for a chart drawn over one of them, where both can be drawn."""
    if not chart.group_by or chart.group_by[0] not in TIME_GRAINS:
        return []
    grains = []
    for grain in TIME_GRAINS:
        option = chart.model_copy(update={"group_by": [grain] + chart.group_by[1:]})
        if grain == chart.group_by[0] or not check_chart(model, option):
            grains.append({"id": grain, "label": model.dimensions[grain]["label"]})
    return grains if len(grains) > 1 else []


def drill_spec(model, chart, value, to, series_value=None):
    """The chart one level down: the clicked value becomes a filter, and the chart is drawn
    by the dimension chosen. Its form changes where the old one cannot show the new cut."""
    info = drill_info(model, chart)
    if not info:
        raise ServiceError("invalid_request", "This chart has nothing to drill into.", 422)
    if to not in {o["id"] for o in info["options"]}:
        raise ServiceError("invalid_request", f"This chart cannot be broken down by {to}.", 422)
    if value in (None, ""):
        raise ServiceError("invalid_request", "Choose a point to drill into.", 422)
    x = info["dimension"]
    filters = dict(chart.filters, **{x: str(value)})
    series = chart.series
    if series and series_value not in (None, ""):
        filters[series] = str(series_value)
        series = None
    to_time = bool(model.dimensions[to].get("time"))
    kind = chart.kind
    if kind in ("waterfall", "heatmap"):
        kind = "column" if to_time else "bar"
    elif kind in ("line", "area") and not to_time:
        kind = "bar"
    elif kind in ("bar", "stacked_bar") and to_time:
        kind = "column"
    elif kind == "column" and not to_time:
        kind = "bar"
    if kind == "stacked_bar" and not series and len(chart.measures) == 1:
        kind = "bar"
    if kind in PART_TO_WHOLE and series:
        kind = "stacked_bar"
    drilled = ChartSpec(
        id=f"{chart.id or 'chart'}.drill"[:60], kind=kind, measures=chart.measures,
        group_by=[to], series=series, line=chart.line if kind == "combo" else [],
        filters=filters, period=chart.period)
    if check_chart(model, drilled):
        drilled = drilled.model_copy(update={"kind": "table", "line": []})
    reason = check_chart(model, drilled)
    if reason:
        raise ServiceError("invalid_request", reason, 422)
    return drilled


def provenance(pub, filters=None):
    quality = pub.get("quality") or {}
    return {
        "publication_id": str(pub["id"]), "snapshot_id": str(pub["batch_id"]),
        "semantic_version": pub["semantic_version"], "scope": "finance_ledger",
        "filters": {k: v for k, v in (filters or {}).items() if v is not None},
        "loaded_at": str(pub.get("loaded_at", "")), "as_of": str(pub.get("as_of") or ""),
        "analysis_date": str(pub.get("as_of") or ""),
        "source_as_of": str(pub["as_of"]) if pub.get("as_of") else None,
        "load_label": pub.get("label"), "sample": bool(quality.get("sample")),
        "source": quality.get("source"),
        "controls": {"passed": quality.get("controls_passed"),
                     "total": quality.get("controls_total")},
        "calculation_basis": "Amounts in AED. Balances as of the load date; flows over the period shown.",
        "source_authority": "awaiting_finance_sign_off",
        "definition_review_status": "reconciled_to_sample_ledger",
    }


def dashboard_row(dashboard_id, user_id):
    row = one("SELECT * FROM app.dashboards WHERE id=:id AND (user_id=:u OR is_template)",
              {"id": dashboard_id, "u": user_id})
    if not row:
        raise ServiceError("not_found", "Dashboard not found.", 404)
    return row
