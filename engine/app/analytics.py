"""Registered finance views. Every figure is a compiler request from a dashboard template."""

from datetime import date

from sqlalchemy import text

from app.dashboards import (
    ChartSpec,
    DashboardSpec,
    TileSpec,
    check_chart,
    drill_spec,
    follows_page,
    has_time,
    outside_access,
    page_filters,
    provenance,
    render,
    render_chart,
    render_tile,
    template,
)
from app.db import all_rows, analytics_connection, publications
from app.domain import model_for
from app.errors import ServiceError
from app.semantic_model import (
    COMPARE_MODES,
    PERIODS,
    add_months,
    describe_measure,
    measure_states,
    period_label,
    view_scope,
)

__all__ = ["provenance", "filter_options", "catalog", "templates", "standard_dashboard",
           "render_element", "find_chart", "chart", "kpis", "metric_definitions", "dashboard",
           "dimension_values", "drill_chart"]

PAGE_PERIODS = ["this_month", "last_month", "this_quarter", "last_quarter", "year_to_date",
                "last_12_months", "all"]


def calendar_periods(first, as_of):
    """Years, quarters and months from the first month with data to the load date, latest first."""
    first = date(first.year, first.month, 1)
    months, day = [], date(as_of.year, as_of.month, 1)
    while day >= first:
        months.append(day)
        day = add_months(day, -1)
    quarters = list(dict.fromkeys(f"{d.year}-Q{(d.month - 1) // 3 + 1}" for d in months))
    years = list(dict.fromkeys(str(d.year) for d in months))
    return ([{"value": y, "label": period_label(y, as_of), "group": "Years"} for y in years]
            + [{"value": q, "label": period_label(q, as_of), "group": "Quarters"}
               for q in quarters]
            + [{"value": f"{d:%Y-%m}", "label": period_label(f"{d:%Y-%m}", as_of),
                "group": "Months"} for d in months])


def filter_options(pub):
    """Values the page filters offer, within what this person may see."""
    with analytics_connection(pub) as conn:
        entities = [dict(r) for r in all_rows(
            "SELECT business, entity, entity_name FROM analytics.v_entities ORDER BY business, entity_name",
            connection=conn)]
        projects = [dict(r) for r in all_rows(
            """SELECT business, entity, project, project_name, project_status
               FROM analytics.v_projects ORDER BY project_name""", connection=conn)]
    with analytics_connection(pub, scope={"allowed_businesses": "*", "allowed_projects": "*"}) as conn:
        # The calendar of the load, not of what this person sees: periods are not data.
        first = conn.execute(text("SELECT min(month) FROM analytics.v_cash_monthly")).scalar()
    as_of = pub["as_of"]
    return {
        "businesses": sorted({e["business"] for e in entities}),
        "entities": [{"value": e["entity"], "label": e["entity_name"], "business": e["business"]}
                     for e in entities],
        "projects": [{"value": p["project"], "label": p["project_name"],
                      "business": p["business"], "entity": p["entity"],
                      "status": p["project_status"]} for p in projects],
        "periods": [{"value": key, "label": PERIODS[key], "group": "Relative to the load"}
                    for key in PAGE_PERIODS]
        + (calendar_periods(first, as_of) if first else []),
        "compare": [{"value": k, "label": v} for k, v in COMPARE_MODES.items()],
        "loads": [{"publication_id": str(p["id"]), "as_of": str(p["as_of"]), "label": p["label"],
                   "active": p["id"] == pub["id"]} for p in publications()],
    }


def dimension_values(pub, dimensions, filters=None):
    """The values a dimension filter offers, from every view that carries the dimension,
    within this person's access and the page's business, entity and project."""
    from app.modules.figures.domains import domains_of_views, rows_open
    from app.platform.actor import current_actor

    model = model_for(pub["semantic_version"])
    result = {}
    for dimension in dict.fromkeys(dimensions):
        info = model.dimensions.get(dimension)
        if not info or info.get("time"):
            raise ServiceError("invalid_request", f"{dimension} is not a dimension filter.", 422)
        values = set()
        for name in model.views:
            column = model.dimension_column(name, dimension)
            # Names of customers and vendors come only from views the person's role opens.
            rows = rows_open(current_actor(), domains_of_views([name])) if column else ()
            if rows == ():
                continue
            with analytics_connection(pub, view_scope(model, name, filters), rows) as conn:
                # Identifiers come from the published model, never from the request.
                values |= {str(v) for v in conn.execute(text(
                    f"SELECT DISTINCT {column} FROM analytics.{name} "
                    f"WHERE {column} IS NOT NULL LIMIT 201")).scalars()}
        order = info.get("order") or []
        ranked = sorted(values, key=lambda v: (order.index(v) if v in order else len(order), v))
        result[dimension] = {"label": info["label"], "values": ranked[:200],
                             "truncated": len(ranked) > 200}
    return result


def catalog(pub):
    model = model_for(pub["semantic_version"])
    states = measure_states(pub)
    return {
        "measures": [describe_measure(model, m, states[m]) for m in model.measures],
        "dimensions": [{"id": d, "label": info["label"], "time": bool(info.get("time"))}
                       for d, info in model.dimensions.items()],
        "periods": [{"value": k, "label": v} for k, v in PERIODS.items()],
        "views": [{"name": name, "label": v["label"], "grain": v["grain"]}
                  for name, v in model.views.items()],
        "semantic_version": pub["semantic_version"],
        "sample": bool((pub.get("quality") or {}).get("sample")),
    }


def templates(pub):
    model = model_for(pub["semantic_version"])
    return [{"id": d["id"], "title": d["title"], "description": d.get("description"),
             "order": d.get("order")} for d in model.dashboards.values()]


def standard_dashboard(pub, template_id, filters=None, job_id=None, compare=True):
    model = model_for(pub["semantic_version"])
    return render(pub, template(model, template_id), filters, job_id, compare)


def render_element(pub, kind, element, filters=None, job_id=None):
    """Render one tile or chart specification: a pin, a room's figure, a drilled or regrouped
    chart. A period in the filters applies over the element's own, as on a dashboard."""
    model = model_for(pub["semantic_version"])
    states = measure_states(pub)
    filters = {k: v for k, v in (filters or {}).items() if v not in (None, "")}
    explicit = has_time(filters)
    if kind == "tile":
        spec = TileSpec.model_validate(element)
        if spec.measure not in model.measures:
            raise ServiceError("invalid_request", "That figure is not in the KPI catalogue.", 422)
        spec = spec.model_copy(update={"period": follows_page(spec.period, explicit)})
        return render_tile(model, pub, spec, filters, states, job_id)
    spec = ChartSpec.model_validate(element)
    spec = spec.model_copy(update={"period": follows_page(spec.period, explicit)})
    reason = check_chart(model, spec)
    if reason:
        raise ServiceError("invalid_request", reason, 422)
    return render_chart(model, pub, spec, filters, states, 0, job_id)


def drill_chart(pub, element, value, to, series_value=None, filters=None, job_id=None):
    """A chart one level down from the point clicked, drawn on the current load."""
    model = model_for(pub["semantic_version"])
    chart = ChartSpec.model_validate(element)
    drilled = drill_spec(model, chart, value, to, series_value)
    return render_element(pub, "chart", drilled.model_dump(mode="json", exclude_none=True),
                          filters, job_id)


def find_chart(model, chart_id):
    """A chart from the standard views, by 'template.chart' or by its own id."""
    for template_id, raw in model.dashboards.items():
        for section in raw["sections"]:
            for item in section.get("charts", []):
                if chart_id in (item.get("id"), f"{template_id}.{item.get('id')}"):
                    return ChartSpec.model_validate(item), DashboardSpec.model_validate(raw)
    raise ServiceError("unknown_chart", "Unknown registered chart.", 404)


def chart(chart_id, pub, filters=None, job_id=None, as_of=None):
    model = model_for(pub["semantic_version"])
    spec, parent = find_chart(model, chart_id)
    spec = spec.model_copy(update={"period": follows_page(spec.period, has_time(filters))})
    return render_chart(model, pub, spec, page_filters(parent, filters), measure_states(pub),
                        0, job_id)


def metric_definitions(pub):
    model = model_for(pub["semantic_version"])
    states = measure_states(pub)
    return [describe_measure(model, m, states[m]) for m in model.measures]


def kpis(pub, filters=None, job_id=None, measures=None):
    """Headline figures: the overview tiles, or the measures asked for, less the ones outside
    the person's access."""
    model = model_for(pub["semantic_version"])
    overview = template(model, "overview")
    page = page_filters(overview, filters)
    states = measure_states(pub)
    tiles = ([TileSpec(measure=m) for m in measures] if measures
             else [t for s in overview.sections for t in s.tiles])
    cards = []
    for tile in tiles:
        try:
            cards.append(render_tile(model, pub, tile, page, states, job_id))
        except ServiceError as error:
            if not outside_access(error):
                raise
    return {"cards": cards, "provenance": provenance(pub, page)}


def dashboard(pub, filters=None, job_id=None, as_of=None, template_id="overview"):
    return standard_dashboard(pub, template_id, filters, job_id)
