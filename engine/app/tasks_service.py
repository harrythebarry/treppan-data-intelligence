"""Tasks tracked to a KPI. A task closes only when the work is done and the figure has moved."""

from datetime import date
from decimal import Decimal

from sqlalchemy import text

from app.db import all_rows, analytics_connection, engine, json_param, one
from app.domain import model_for
from app.identity import personas
from app.modules.figures.domains import domains_of_measures, reading_scope, rows_open, tracked_opens
from app.platform.actor import (
    acting_as,
    current_actor,
    grants_from_legacy,
    legacy_view,
    record_read,
    system_actor,
)
from app.platform.actor import covers as scope_covers
from app.platform.errors import DataError
from app.semantic_model import measure_value, resolve_period

# Verification reads the figure as the organisation records it, not as one viewer may see it.
SYSTEM = {"allowed_businesses": "*", "allowed_projects": "*"}
STATES = {
    "open": "Open", "in_progress": "In progress", "awaiting_figure": "Done, awaiting figure",
    "figure_moved": "Figure moved", "closed": "Closed, verified", "cancelled": "Cancelled",
}


def moved(task):
    """The figure met its target on a load later than the one the task was raised on."""
    return bool(task["target_met"]) and task["current_as_of"] is not None \
        and task["baseline_as_of"] is not None and task["current_as_of"] > task["baseline_as_of"]


def state_of(task):
    if task["work_status"] == "cancelled":
        return "cancelled"
    if task["work_status"] == "done":
        return "closed" if task["closed_at"] else "awaiting_figure"
    return "figure_moved" if moved(task) else task["work_status"]


def freeze_request(pub, measure_id, filters, page_filters, period, scope=None):
    """Fix the period to dates, so 'October' stays October on later loads, and the rows of the
    figure's domain open to the person who raised it, so the figure does not depend on who looks
    at it later and never totals more than they could see."""
    page = dict(page_filters or {})
    start, end = resolve_period(period or page.pop("period", None), pub["as_of"])
    if not start and not end:
        parse = lambda v: date.fromisoformat(v) if v else None  # noqa: E731
        start, end = parse(page.get("date_from")), parse(page.get("date_to"))
    return {
        "measure": measure_id, "filters": filters or {},
        "page_filters": {k: v for k, v in page.items()
                         if k in ("business", "entity", "project") or k.startswith("where.")},
        "date_from": start.isoformat() if start else None,
        "date_to": end.isoformat() if end else None,
        "scope": legacy_view(reading_scope(domains_of_measures([measure_id]), scope)),
    }


def read_value(pub, request):
    parse = lambda v: date.fromisoformat(v) if v else None  # noqa: E731
    value, dataset = measure_value(
        pub, request["measure"], request["filters"], request["page_filters"],
        date_from=parse(request.get("date_from")), date_to=parse(request.get("date_to")),
        scope=request.get("scope") or SYSTEM)
    return value, dataset


def place_of(pub, request):
    """The rows a task's figure is read on, as a scope: its business or project, or everything
    the person who raised it could see."""
    from app.modules.figures.service import locate

    page, filters = request.get("page_filters") or {}, request.get("filters") or {}
    for key in ("project", "entity", "business"):
        for named in (page.get(key), filters.get(key)):
            names = named if isinstance(named, list) else [named] if named else []
            if not names:
                continue
            grants = []
            for name in names:
                try:
                    grants.append(locate(pub, name)[2])
                except DataError:
                    return "*"          # a name the load no longer has: nothing narrows it
            return tuple(grants)
    return grants_from_legacy(request.get("scope") or SYSTEM)


def figure_level(task, pub):
    """How the current actor may see a task's figure: `view` on its domain over its rows;
    `tracked` (its value when raised, now, and the target) when they own, raised or watch the
    task and the domain is open to them at Tracked; or None. The task is what ties them to a
    tracked figure; it opens nothing outside the rows they hold (`tracked_opens`, shared with the
    figures service)."""
    actor = current_actor()
    domains, rows = domains_of_measures([task["measure_id"]]), place_of(pub, task["request"])
    if scope_covers(rows_open(actor, domains), rows):
        level = "view"
    elif tracked_opens(actor, domains, rows,
                       actor.id in (task["created_by"], task["owner_id"], *task["watchers"])):
        level = "tracked"
    else:
        return None
    record_read(domains, rows)
    return level


def met(task, value):
    if value is None:
        return False
    value, target = Decimal(str(value)), Decimal(str(task["target_value"]))
    return value >= target if task["target_op"] == "gte" else value <= target


def log(conn, task_id, actor, kind, detail=None):
    conn.execute(
        text("INSERT INTO app.task_events(task_id,actor,kind,detail) VALUES(:t,:a,:k,CAST(:d AS jsonb))"),
        {"t": task_id, "a": actor, "k": kind, "d": json_param(detail or {})})


def refresh_tasks(pub):
    """Read each live task's figure on this load and update its state."""
    rows = all_rows(
        """SELECT * FROM app.tasks WHERE work_status<>'cancelled' AND closed_at IS NULL
           AND (current_as_of IS DISTINCT FROM :a OR current_value IS NULL)
           AND baseline_as_of<=:a""", {"a": pub["as_of"]})
    for task in rows:
        with acting_as(system_actor("system:verify")):
            value, _ = read_value(pub, task["request"])
        reached = met(task, value)
        with engine().begin() as conn:
            conn.execute(
                text("""UPDATE app.tasks SET current_value=:v,current_as_of=:a,target_met=:m,
                        updated_at=now() WHERE id=:id"""),
                {"v": value, "a": pub["as_of"], "m": reached, "id": task["id"]})
            if reached != task["target_met"]:
                log(conn, task["id"], "system",
                    "figure_reached_target" if reached else "figure_fell_back",
                    {"value": str(value), "as_of": str(pub["as_of"])})
            if reached and task["work_status"] == "done" and pub["as_of"] > task["baseline_as_of"]:
                close(conn, task["id"], pub, value)


def close(conn, task_id, pub, value):
    conn.execute(
        text("""UPDATE app.tasks SET closed_at=now(),closed_publication_id=:p,updated_at=now()
                WHERE id=:id AND closed_at IS NULL"""), {"p": pub["id"], "id": task_id})
    log(conn, task_id, "system", "closed_verified",
        {"value": str(value), "as_of": str(pub["as_of"])})


def names_of(value):
    """A person's businesses or projects as a list, or None for all."""
    if isinstance(value, list):
        return value
    return None if value in (None, "*") else value.split("|")


def covers(person, business, project):
    """Whether a person is accountable for the whole area. No business means the whole group,
    no project means every project in the business."""
    businesses, projects = names_of(person["businesses"]), names_of(person["projects"])
    if businesses is not None and business not in businesses:
        return False
    if projects is not None and project not in projects:
        return False
    return True


def suggest_people(pub, measure_id, filters, page_filters):
    """Owner from the KPI's owning department who covers the area; watchers from who is
    accountable for the area. No owner is suggested when nobody in that department covers it."""
    model = model_for(pub["semantic_version"])
    department = model.measures[measure_id]["owner"]
    with analytics_connection(pub, scope=SYSTEM) as conn:
        people = [dict(r) for r in all_rows(
            "SELECT person_code,person_name,title,department,businesses,projects FROM analytics.v_people",
            connection=conn)]
        projects = {r["project_name"]: dict(r) for r in all_rows(
            "SELECT project,project_name,business FROM analytics.v_projects", connection=conn)}
        entities = [dict(r) for r in all_rows(
            "SELECT business,entity,entity_name FROM analytics.v_entities", connection=conn)]
    by_code = {p["project"]: p for p in projects.values()}
    page, filters = page_filters or {}, filters or {}
    business = page.get("business") or filters.get("business")
    project = page.get("project")
    name = filters.get("project")
    if isinstance(name, str) and name in projects:
        project = projects[name]["project"]
    if project and not business and project in by_code:
        business = by_code[project]["business"]
    entity = next((e for e in entities if e["entity"] == page.get("entity")
                   or e["entity_name"] == filters.get("entity")), None)
    if entity and not business:
        business = entity["business"]
    if isinstance(business, list):
        business = business[0] if len(business) == 1 else None

    def narrowness(p):
        return (0 if p["projects"] != "*" else 1, 0 if p["businesses"] != "*" else 1)

    in_area = [p for p in people if covers(p, business, project)]
    owners = sorted([p for p in in_area if p["department"] == department], key=narrowness)
    owner = owners[0] if owners else None
    watchers = [p for p in in_area if p["person_code"] != (owner or {}).get("person_code")
                and (p["person_code"] == "cfo"
                     or (business and p["businesses"] != "*" and p["department"] in (
                         "Operations", "Sales")))]
    return {
        "department": department, "business": business, "project": project,
        "owner": owner, "watchers": watchers[:3],
        "people": sorted(people, key=lambda p: p["person_name"]),
        "reason": f"{department} owns this KPI" + (
            f"; {owner['person_name']} covers this area" if owner
            else f"; nobody in {department} covers this area, so choose the owner"),
    }


def person_names():
    with_scope = one("SELECT publication_id FROM ops.active_publication WHERE singleton")
    names = {pid: p["name"] for pid, p in personas().items()}
    if with_scope:
        from app.db import publication

        pub = publication()
        with analytics_connection(pub, scope=SYSTEM) as conn:
            for row in all_rows("SELECT person_code,person_name FROM analytics.v_people",
                                connection=conn):
                names.setdefault(row["person_code"], row["person_name"])
    return names
