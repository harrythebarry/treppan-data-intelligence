"""The figures service: the only way a module reads a figure (docs/ARCHITECTURE.md sections 4-6).

Every read runs through the engine's compiler (`app.semantic_model.run_request`) with the
actor's scope, so the views cut the rows; this service applies the levels on top:

- `view` / `export` on the measure's domain opens its figures within the actor's scope;
- `tracked` opens only the figure of a task the actor owns, raised or watches, on that task's
  slice (`app.modules.access.service.tracked`); never a chart, a transaction or an export;
- `none` opens nothing.

A slice is `Group` (everything the actor's access covers), a business, a legal entity or a
project, by name or code (D6). A slice the actor's scope does not wholly cover is refused,
so a figure is never shown under a name wider than what it was computed on.

Public functions (see harness/memory/figures-api.md): kpis, kpi, figure, widgets, widget,
widget_data, dimensions, figure_evidence, transactions, export_widget, sees, register_around.
"""

from __future__ import annotations

import csv
import io
import unicodedata
from collections.abc import Callable, Mapping
from datetime import date
from decimal import Decimal
from functools import wraps

from sqlalchemy import text

from app import db
from app.domain import model_for
from app.errors import ServiceError
from app.modules.access import service as access
from app.platform import audit
from app.platform.actor import Actor, Scope, ScopeGrant, acting_as, covers
from app.platform.errors import DataError
from app.semantic_model import (
    MetricRequest,
    comparison,
    drill,
    measure_states,
    run_request,
)

from . import adapter
from .adapter import num
from .domains import (
    at_level,
    domain_of,
    domains_of_measures,
    domains_of_views,
    minimum_level,
    opens_measures,
    reading_scope,
    require_measures,
    rows_open,
    sees_measure,
    tracked_opens,
)
from .widgets import TRACKED_PREFIX, stored_widget, stored_widgets

GROUP = "Group"
UNITS = {"AED": "aed", "%": "pct", "days": "days"}
CERT = {"certified": "certified", "under_review": "review"}
DEFAULT_FLOW_PERIOD = "year_to_date"


def as_the_actor(fn):
    """Run a service function as the actor it is given: the engine code underneath reads the
    current actor, and a job may ask for somebody else's view."""
    @wraps(fn)
    def run(actor: Actor, *args, **kwargs):
        with acting_as(actor):
            return fn(actor, *args, **kwargs)
    return run


# -- loads ---------------------------------------------------------------------------------
def active_load(load: str | None = None) -> dict:
    try:
        pub = db.publication(load) if load else db.publication()
    except Exception as error:  # a malformed id is not a load
        raise DataError("not_found", "No such load.") from error
    if not pub:
        raise DataError("not_found" if load else "data_unavailable", "No load is published.")
    return pub


def present_load(pub: Mapping) -> dict:
    latest = db.publications()
    newest = latest[-1]["id"] if latest else pub["id"]
    loaded = pub.get("loaded_at") or pub["created_at"]
    as_of = pub["as_of"]
    # The label is the date the figures are as of; `at` is when the copy was loaded.
    return {"id": str(pub["id"]), "at": loaded.isoformat(), "label": f"{as_of:%-d %b %Y}",
            "stale": pub["id"] != newest, "asOf": str(as_of)}


# -- the catalogue ---------------------------------------------------------------------------
def _model(pub):
    return model_for(pub["semantic_version"])


def unit_of(measure: Mapping) -> str:
    return UNITS.get(measure.get("unit", "AED"), "count")


def present_kpi(measure: Mapping, state: Mapping | None) -> dict:
    out = {"id": measure["id"], "label": measure["label"], "domain": domain_of(measure["id"]),
           "unit": unit_of(measure), "owner": measure["owner"],
           "cert": CERT.get((state or {}).get("state"), "review"),
           "up": measure.get("good", "up") == "up",
           # Additive: what the catalogue says about it.
           "kind": measure["kind"], "definition": measure["definition"],
           "signoff": (state or {}).get("label"), "signoffState": (state or {}).get("state")}
    return out


def kpis(actor: Actor) -> list[dict]:
    """Every KPI's definition (no figure), each with whether the actor sees its figures."""
    pub = active_load()
    model, states = _model(pub), measure_states(pub)
    return [dict(present_kpi(m, states[mid]), visible=sees_measure(actor, mid))
            for mid, m in model.measures.items()]


def kpi(actor: Actor, kpi_id: str) -> dict:
    pub = active_load()
    model = _model(pub)
    if kpi_id not in model.measures:
        raise DataError("not_found", "That figure is not in the catalogue.")
    return dict(present_kpi(model.measures[kpi_id], measure_states(pub)[kpi_id]),
                visible=sees_measure(actor, kpi_id))


# -- slices ----------------------------------------------------------------------------------
def fold(name: str) -> str:
    """Names compare without accents or case: Brain's 'Tréppan Tower' is the data's 'Treppan Tower'."""
    plain = unicodedata.normalize("NFKD", str(name)).encode("ascii", "ignore").decode()
    return " ".join(plain.casefold().split())


def organisation(pub) -> dict:
    """Every business, entity and project name of the load (names only: never figures)."""
    with db.analytics_connection(pub, scope="*") as conn:
        entities = [dict(r) for r in conn.execute(text(
            "SELECT business, entity, entity_name FROM analytics.v_entities")).mappings()]
        projects = [dict(r) for r in conn.execute(text(
            "SELECT business, entity, project, project_name FROM analytics.v_projects")).mappings()]
    return {"entities": entities, "projects": projects,
            "businesses": sorted({e["business"] for e in entities})}


def locate(pub, slice_: str | None) -> tuple[str, dict, ScopeGrant | None]:
    """(the slice's display name, the page filters that cut to it, the rows it is about: None for
    the group). Names only, so it asks nothing about access."""
    if not slice_ or fold(slice_) in (fold(GROUP), "all"):
        return GROUP, {}, None
    org = organisation(pub)
    wanted = fold(slice_)
    for business in org["businesses"]:
        if fold(business) == wanted:
            return business, {"business": business}, ScopeGrant(business, None)
    for e in org["entities"]:
        if wanted in (fold(e["entity_name"]), fold(e["entity"])):
            return e["entity_name"], {"entity": e["entity"]}, ScopeGrant(e["business"], None)
    for p in org["projects"]:
        if wanted in (fold(p["project_name"]), fold(p["project"])):
            return (p["project_name"], {"project": p["project"]},
                    ScopeGrant(p["business"], (p["project"],)))
    raise DataError("not_found", "No company or project by that name.")


def within(rows: Scope, place: ScopeGrant | None) -> bool:
    """Whether these rows wholly cover a place. The group is whatever the rows are, if any."""
    return rows != () if place is None else covers(rows, (place,))


def resolve_slice(actor: Actor, pub, slice_: str | None, rows: Scope | None = None
                  ) -> tuple[str, dict]:
    """(the slice's display name, the page filters that cut to it). Refused when unknown, or not
    wholly inside `rows`: the rows open on the domains being read, or by default everywhere the
    actor holds a position."""
    name, page, place = locate(pub, slice_)
    if place is not None and not within(actor.scope if rows is None else rows, place):
        what = "company" if place.projects is None else "project"
        raise DataError("out_of_scope", f"That {what} is outside your access.")
    return name, page


# -- the level gate --------------------------------------------------------------------------
def level_on(actor: Actor, kpi_id: str, place: ScopeGrant | None, slice_name: str,
             refs=None) -> str | None:
    """How the actor may see a KPI on a place: 'view' when its domain is open there, 'tracked'
    when only a task of theirs on that very slice opens it, else None."""
    domains = domains_of_measures([kpi_id])
    if actor.kind == "system" or within(rows_open(actor, domains, "view"), place):
        return "view"
    rows = None if place is None else (place,)
    if not tracked_opens(actor, domains, rows, True):
        return None             # no task could open it: their tasks need not be read
    refs = access.tracked(actor) if refs is None else refs
    tied = any(t["kpi"] == kpi_id and fold(t["slice"]) == fold(slice_name) for t in refs)
    return "tracked" if tracked_opens(actor, domains, rows, tied) else None


def sees(actor: Actor, kpi_id: str, slice_: str | None = None, refs=None) -> bool:
    """Whether the actor may see a KPI's figure: View or export on its domain where the slice is,
    or Tracked and a task of theirs on that slice. With no slice, anywhere at all. `refs`: the
    actor's tracked tasks, when the caller already has them."""
    if slice_ is None:
        refs = access.tracked(actor) if refs is None and actor.kind != "system" else refs
        return sees_measure(actor, kpi_id) or any(
            t["kpi"] == kpi_id and sees(actor, kpi_id, t["slice"], refs) for t in refs or [])
    try:
        name, _, place = locate(active_load(), slice_)
    except DataError:
        return False
    return level_on(actor, kpi_id, place, name, refs) is not None


def rows_of(actor: Actor, measure: Mapping) -> Scope:
    """Where the rows behind a figure are open. They need View on the measure's domain and on
    every domain of the view they come from: scheduled receipts is a cash figure, but its rows
    are customers' instalments."""
    return rows_open(actor, domains_of_measures([measure["id"]])
                     + domains_of_views([measure["view"]]))


# -- figures ---------------------------------------------------------------------------------
def default_period(measure: Mapping) -> str | None:
    return DEFAULT_FLOW_PERIOD if measure["kind"] in ("flow", "projection") else None


def _run(pub, request: dict, page: dict) -> dict:
    try:
        return run_request(pub, request, page)
    except DataError:
        raise
    except ServiceError as error:
        raise DataError("invalid", error.message if hasattr(error, "message") else str(error)) \
            from error


def trend(pub, measure_id: str, page: dict, months: int = 6) -> list:
    """Month ends, oldest first: a flow's monthly total or a balance's month-end history; a
    balance with no history has one point per load."""
    model = _model(pub)
    measure = model.measures[measure_id]
    if measure["kind"] in ("flow", "series") or measure.get("month_end") in model.measures:
        try:
            data = run_request(pub, MetricRequest(measures=[measure_id], group_by=["month"],
                                                  period="last_12_months"), page)
        except ServiceError:
            return []
        rows = sorted(data["rows"], key=lambda r: str(r["month"]))
        return [num(r[measure_id.lower()]) for r in rows][-months:]
    values = []
    for earlier in db.publications():
        if earlier["as_of"] > pub["as_of"]:
            continue
        try:
            data = run_request(earlier, MetricRequest(measures=[measure_id]), page)
        except ServiceError:
            continue
        values.append(num(data["rows"][0][measure_id.lower()]) if data["rows"] else None)
    return values[-months:]


@as_the_actor
def figure(actor: Actor, kpi_id: str, slice_: str | None = GROUP, load: str | None = None,
           period: str | None = None) -> dict:
    """A KPI's value on a load (the active one by default), for one slice, cut to the actor."""
    pub = active_load(load)
    model = _model(pub)
    if kpi_id not in model.measures:
        raise DataError("not_found", "That figure is not in the catalogue.")
    name, page, place = locate(pub, slice_)
    level = level_on(actor, kpi_id, place, name)
    if level is None:
        raise DataError("out_of_scope", "This figure is outside your access.")
    measure = model.measures[kpi_id]
    only = level == "tracked"
    if only and (load or (period and period != default_period(measure))):
        raise DataError("out_of_scope", "A tracked figure is shown as it is now only.")
    page = dict(page)
    chosen = period or default_period(measure)
    if chosen:
        page["period"] = chosen
    with at_level("tracked" if only else minimum_level()):
        rows = reading_scope(domains_of_measures([kpi_id]))
        if not within(rows, place):     # an export of a place they may only view
            raise DataError("out_of_scope", "This figure is outside your access.")
        data = _run(pub, {"measures": [kpi_id]}, page)
    if data["not_filtered_by"]:
        raise DataError("invalid", f"{measure['label']} cannot be cut to {name}.")
    value = num(data["rows"][0][kpi_id.lower()]) if data["rows"] else None
    # Tracked opens one value, now: no earlier figure and no history.
    before = None if only else comparison(pub, kpi_id, value, data, {}, page)
    db.current_load.set(str(pub["id"]))
    out = {"kpi": kpi_id, "slice": name, "value": value,
           "prev": num(before["value"]) if before else None,
           "trend": [] if only else trend(pub, kpi_id, page), "load": present_load(pub),
           # Additive: how the figure was read and what it compares with.
           "unit": unit_of(measure), "period": data["period"].get("label"),
           "asOf": data["as_of"]}
    if name == GROUP and rows != "*":
        # "Group" is everywhere the figure's domain is open: say where, so it is not read as more.
        out["within"] = sorted({g.business for g in rows})
    if before:
        out["change"] = num(Decimal(str(before["delta"])))
        out["compareLabel"] = before["label"]
    return out


# -- widgets ---------------------------------------------------------------------------------
def widgets(actor: Actor) -> list[dict]:
    """The widget library (definitions, no figures), with the tracked widgets of the actor's
    own tasks first. Each says whether the actor sees what it draws."""
    refs = access.tracked(actor)
    tracked = [tracked_widget(t) for t in refs]
    return [*tracked, *(dict(w, visible=widget_visible(actor, w, refs)) for w in stored_widgets())]


def tracked_widget(task: Mapping) -> dict:
    pub = active_load()
    model = _model(pub)
    measure = model.measures.get(task["kpi"])
    if measure is None:
        raise DataError("not_found", "That figure is not in the catalogue.")
    return {"id": f"{TRACKED_PREFIX}{task['id']}", "type": "kpi",
            "title": f"{measure['label']}, {task['slice']}", "kpi": task["kpi"],
            "request": {"kpi": task["kpi"], "slice": task["slice"]}, "route": "certified",
            "domain": domain_of(task["kpi"]), "visible": True}


WidgetSource = Callable[[Actor, str], "dict | None"]
_widget_sources: dict[str, WidgetSource] = {}


def register_widgets(prefix: str, source: WidgetSource) -> None:
    """A module serves tiles of its own that are not in the library (a board's, an answer's). `source(actor, id)`
    answers the definition in the library's shape, without `visible`, or None when the actor may not open what holds
    it. It carries no figure: what it draws is computed here, with the reader's levels and rows."""
    taken = [TRACKED_PREFIX, *(p for p in _widget_sources if p != prefix)]
    if not prefix.endswith("-") or any(p.startswith(prefix) or prefix.startswith(p) for p in taken):
        raise ValueError(f"widget prefix {prefix!r} must end with '-' and overlap no other")
    _widget_sources[prefix] = source


def widget(actor: Actor, widget_id: str) -> dict:
    for prefix, source in _widget_sources.items():
        if widget_id.startswith(prefix):
            w = source(actor, widget_id)
            if w is None:
                raise DataError("not_found", "No such widget.")
            return dict(w, id=widget_id, visible=widget_visible(actor, w))
    if widget_id.startswith(TRACKED_PREFIX):
        task_id = widget_id[len(TRACKED_PREFIX):]
        task = next((t for t in access.tracked(actor) if t["id"] == task_id), None)
        if task is None:
            raise DataError("not_found", "No such widget.")
        return tracked_widget(task)
    w = stored_widget(widget_id)
    return dict(w, visible=widget_visible(actor, w))


def widget_measures(w: Mapping) -> list[str]:
    spec = w.get("spec") or {}
    element = spec.get("element") or {}
    return list(element.get("measures") or [element.get("measure") or w["kpi"]])


def widget_visible(actor: Actor, w: Mapping, refs=None) -> bool:
    measures = widget_measures(w)
    if w["type"] == "kpi" and len(measures) == 1:
        slice_ = (w.get("request") or {}).get("slice") or GROUP
        return sees(actor, measures[0], slice_, refs)
    return opens_measures(actor, measures)


def page_from_filters(actor: Actor, pub, filters: Mapping | None, rows: Scope | None = None
                      ) -> tuple[dict, list[str]]:
    """The app's Filters (period, company, project, cross) as the compiler's page filters, and
    notes for what could not be applied. `rows`: where the domains being read are open."""
    filters = {k: v for k, v in (filters or {}).items() if v not in (None, "", "All")}
    page, notes = {}, []
    if filters.get("period"):
        page["period"] = str(filters["period"])
    for key in ("company", "project", "cross"):
        if not filters.get(key):
            continue
        try:
            _, cut = resolve_slice(actor, pub, filters[key], rows)
        except DataError as error:
            if key == "cross" and error.code == "not_found":
                # A selected bar that is no company or project (a customer, an age).
                notes.append(f"Not narrowed to {filters[key]}")
                continue
            raise
        page.update(cut)
        if key == "cross":
            notes.append(f"Filtered to {filters[key]}")
    return page, notes


@as_the_actor
def widget_data(actor: Actor, widget_id: str, filters: Mapping | None = None) -> dict:
    """What a widget draws, in the app's WidgetData shape, computed by the compiler as the actor."""
    pub = active_load()
    w = widget(actor, widget_id)
    spec = w.get("spec") or {"kind": "tile", "element": {"measure": w["kpi"]}}
    if w["type"] == "kpi":
        element = spec["element"]
        slice_ = (w.get("request") or {}).get("slice") or GROUP
        page, _ = page_from_filters(actor, pub, filters)
        if slice_ == GROUP:
            slice_ = page.get("project") or page.get("entity") or page.get("business") or GROUP
        name, _, place = locate(pub, slice_)
        tracked = level_on(actor, element["measure"], place, name) == "tracked"
        if element.get("filters") and tracked:
            raise DataError("out_of_scope", "This figure is outside your access.")
        fig = figure(actor, element["measure"], slice_,
                     period=page.get("period") or (None if tracked else element.get("period")))
        if element.get("filters"):
            fig = filtered_tile(actor, pub, element, fig, page.get("period"))
        return {"kind": "kpi", "unit": fig["unit"], "figure": fig}
    measures = widget_measures(w)
    rows = reading_scope(domains_of_measures(measures))
    page, notes = page_from_filters(actor, pub, filters, rows)
    compare = (filters or {}).get("compare") or (w.get("request") or {}).get("compare")
    return adapter.render(pub, w, page, notes, compare=compare == "last_year")


def filtered_tile(actor: Actor, pub, element: Mapping, fig: dict, period: str | None) -> dict:
    """A tile with its own filter (disputed invoices): the value with that filter, and what it
    was before. Its trend is left out: the figure's own trend is of the whole KPI."""
    _, page = resolve_slice(actor, pub, fig["slice"])
    page = dict(page)
    model = _model(pub)
    measure = model.measures[element["measure"]]
    chosen = period or element.get("period") or default_period(measure)
    if chosen:
        page["period"] = chosen
    data = _run(pub, {"measures": [element["measure"]], "filters": element["filters"]}, page)
    value = num(data["rows"][0][element["measure"].lower()]) if data["rows"] else None
    before = comparison(pub, element["measure"], value, data, element["filters"], page)
    out = {k: v for k, v in fig.items() if k not in ("change", "compareLabel")}
    out.update(value=value, prev=num(before["value"]) if before else None, trend=[])
    if before:
        out.update(change=num(Decimal(str(before["delta"]))), compareLabel=before["label"])
    return out


# -- dimensions ------------------------------------------------------------------------------
@as_the_actor
def dimensions(actor: Actor) -> dict:
    """Slicer choices: the periods of the load, and the companies and projects the actor's
    access covers (a company only when it is wholly covered)."""
    pub = active_load()
    from app.analytics import filter_options

    options = filter_options(pub)
    companies = [b for b in options["businesses"] 
                 if within(actor.scope, ScopeGrant(b, None))]
    projects = [{"name": p["label"], "company": p["business"], "code": p["value"]}
                for p in options["projects"]]
    periods = [{"id": p["value"], "label": p["label"]} for p in options["periods"]]
    return {"periods": periods, "companies": companies, "projects": projects,
            "load": present_load(pub)}


# -- evidence on a figure --------------------------------------------------------------------
AroundSource = Callable[[Actor, str, str], "tuple[list[dict], int]"]
_around: dict[str, AroundSource] = {}


def register_around(name: str, source: AroundSource) -> None:
    """A module adds what sits around a figure: (actor, kpi, slice) -> (items the actor may
    open as {kind: room|case|task|meeting, id, title}, count of those they may not)."""
    _around[name] = source


@as_the_actor
def transactions(actor: Actor, kpi_id: str, slice_: str | None = GROUP, limit: int = 20,
                 load: str | None = None) -> dict:
    """The rows behind a figure: needs View or export on its domain (tracked never opens rows)."""
    pub = active_load(load)
    model = _model(pub)
    if kpi_id not in model.measures:
        raise DataError("not_found", "That figure is not in the catalogue.")
    measure = model.measures[kpi_id]
    name, page, place = locate(pub, slice_)
    if not within(rows_of(actor, measure), place):
        raise DataError("out_of_scope", "The rows behind this figure are outside your access.")
    page = dict(page)
    if default_period(measure):
        page["period"] = default_period(measure)
    result = drill(pub, kpi_id, page_filters=page, limit=limit)
    return {"slice": name, "rows": [{k: num(v) if k.endswith("_aed") else v
                                     for k, v in row.items()} for row in result["rows"]["rows"]],
            "columns": result["rows"]["columns"], "total": result["row_total"],
            "order": measure.get("drill_order")}


def present_transaction(row: Mapping, measure: Mapping) -> dict:
    columns = measure.get("drill_columns") or []
    order = measure.get("drill_order")
    ref_column = next((c for c in columns if c in ("txn_id", "invoice_no", "doc_no", "unit",
                                                   "account_label", "entity_name")), columns[0])
    where = next((row.get(c) for c in ("project_name", "entity_name", "account_label",
                                       "bank_name") if row.get(c)), "")
    note = next((row.get(c) for c in ("description", "counterparty", "customer", "vendor",
                                      "status", "close_status") if row.get(c)), "")
    return {"ref": str(row.get(ref_column) or ""), "where": str(where),
            "amount": num(row.get(order)) if order else None, "note": str(note)}


@as_the_actor
def figure_evidence(actor: Actor, kpi_id: str, slice_: str | None = GROUP) -> dict:
    pub = active_load()
    model = _model(pub)
    if kpi_id not in model.measures:
        raise DataError("not_found", "That figure is not in the catalogue.")
    name, _, place = locate(pub, slice_)
    if place is not None and not within(actor.scope, place):
        raise DataError("out_of_scope", "That place is outside your access.")
    measure = model.measures[kpi_id]
    state = measure_states(pub)[kpi_id]
    seen = level_on(actor, kpi_id, place, name) is not None
    hidden = 0
    out = {"kpi": present_kpi(measure, state), "slice": name,
           "definition": f"{measure['definition']} {measure['formula']}.",
           "load": present_load(pub), "transactions": [], "around": []}
    if state.get("state") == "certified":
        out["signedOffBy"] = measure["owner"]
    if seen:
        out["figure"] = figure(actor, kpi_id, name)
    else:
        hidden += 1
    if not within(rows_of(actor, measure), place):
        hidden += 1 if seen else 0          # the figure shows, the rows behind it stay closed
    else:
        rows = transactions(actor, kpi_id, name, limit=10)
        out["transactions"] = [present_transaction(r, measure) for r in rows["rows"]]
    for source in list(_around.values()):
        items, more = source(actor, kpi_id, name)
        out["around"].extend({"kind": i["kind"], "id": str(i["id"]), "title": i["title"]}
                             for i in items)
        hidden += int(more or 0)
    out["hiddenCount"] = hidden
    out["signoff"] = state.get("label")
    out["formula"] = measure["formula"]
    return out


# -- export ----------------------------------------------------------------------------------
def export_widget(conn, actor: Actor, widget_id: str, filters: Mapping | None = None) -> dict:
    """A widget's data as CSV, watermarked with the person and the date, cut to their access.
    Needs `export` on every domain the widget reads; tracked figures never export."""
    w = widget(actor, widget_id)
    if w["id"].startswith(TRACKED_PREFIX):
        raise DataError("out_of_scope", "A tracked figure cannot be exported.")
    require_measures(actor, widget_measures(w), "export")
    with at_level("export"):        # only the rows they may export, not all they may view
        data = widget_data(actor, widget_id, filters)
    lines = adapter.csv_rows(data)
    stamp = date.today().isoformat()
    buffer = io.StringIO()
    buffer.write(f"# Exported by {actor.name or actor.id} on {stamp}; cut to their data access\n")
    csv.writer(buffer, lineterminator="\n").writerows(lines)
    audit.record(conn, "widget.exported", "widget", widget_id,
                 after={"filters": {k: v for k, v in (filters or {}).items() if v}})
    return {"filename": f"{widget_id}-{stamp}.csv", "mime": "text/csv",
            "content": buffer.getvalue()}


__all__ = ["GROUP", "active_load", "dimensions", "export_widget", "figure", "figure_evidence",
           "kpi", "kpis", "present_load", "register_around", "resolve_slice",
           "sees", "transactions", "widget", "widget_data", "widgets"]


# -- the engine's own tracked tasks ----------------------------------------------------------
def _engine_tasks(actor: Actor) -> list[dict]:
    """Tasks in the engine's task list (app.tasks, from the engine API) as tracked refs. The
    Brain-task links of the Evidence and Lens modules register their own source."""
    with db.engine().connect() as conn:
        rows = [dict(r) for r in conn.execute(text(
            """SELECT id, measure_id, request, created_by, owner_id, watchers FROM app.tasks
               WHERE work_status <> 'cancelled'
                 AND (owner_id=:me OR created_by=:me OR watchers ? :me)"""),
            {"me": actor.id}).mappings()]
    if not rows:
        return []
    pub = active_load()
    org = organisation(pub)
    names = {**{p["project"]: p["project_name"] for p in org["projects"]},
             **{e["entity"]: e["entity_name"] for e in org["entities"]}}
    out = []
    for r in rows:
        page = (r["request"] or {}).get("page_filters") or {}
        code = page.get("project") or page.get("entity") or page.get("business")
        out.append({"id": str(r["id"]), "kpi": r["measure_id"],
                    "slice": names.get(code, code) if code else GROUP, "owner": r["owner_id"],
                    "raiser": r["created_by"], "watchers": list(r["watchers"] or [])})
    return out


access.register_tracked("engine_tasks", _engine_tasks)
