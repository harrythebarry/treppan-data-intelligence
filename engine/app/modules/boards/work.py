"""Work tiles: how many tasks are open, from Brain, on the people of a project or the projects of a department.

Brain is asked live, as the person looking, so it decides what they may read; nothing is stored. The person also needs
View on the `work` domain in Roles. Ids: `wk-project-<project id>` and `wk-department-<department id>`.
"""

from __future__ import annotations

from app.brain import BrainError, BrainForbidden, BrainUnavailable, brain
from app.platform.actor import Actor
from app.platform.errors import DataError

from . import places

PROJECT, DEPARTMENT = "wk-project-", "wk-department-"


def describe(actor: Actor, widget_id: str) -> dict:
    """What the tile is about: {id, title, kind, ref}. Names only."""
    org = places.org()
    for prefix, kind, found in ((PROJECT, "project", org.projects), (DEPARTMENT, "department", org.departments)):
        if widget_id.startswith(prefix):
            place = next((p for p in found if p.id == widget_id[len(prefix):]), None)
            if place is None:
                break
            title = "Open work by person" if kind == "project" else "Open work by project"
            name = places.name_of(kind, place.id) if kind == "department" else place.name
            return {"id": widget_id, "title": f"{title}, {name}", "kind": kind, "ref": place.id}
    raise DataError("not_found", "No such work tile.")


def offered(actor: Actor) -> list[dict]:
    """The work tiles this person could place: the projects and departments they belong to."""
    if not actor.at_least("work", "view"):
        return []
    org = places.org()
    group = any(p.at == "group" for p in actor.positions)
    ids = [DEPARTMENT + d.id for d in org.departments if group or places.belongs(actor.positions, "department", d.id)]
    ids += [PROJECT + p.id for p in org.projects if not p.archived and (
        group or any(x.at == "project" and x.ref == p.id for x in actor.positions)
        or any(x.at == "department" and x.ref == p.department_id for x in actor.positions)
        or any(x.at == "company" and x.ref == p.company_id for x in actor.positions))]
    return [describe(actor, i) for i in ids]


def data(actor: Actor, widget_id: str) -> dict:
    """The tile's bars as this person may read them, from Brain, now."""
    tile = describe(actor, widget_id)
    if not actor.at_least("work", "view"):
        raise DataError("out_of_scope", "Your role does not open work figures.")
    try:
        if tile["kind"] == "project":
            bars = [(m.name, m.open_tasks) for m in brain().project_members(actor.id, tile["ref"])]
            hidden = 0
        else:
            bars, hidden = [], 0
            for p in places.org().projects:
                if p.department_id != tile["ref"] or p.archived:
                    continue
                try:
                    bars.append((p.name, sum(m.open_tasks for m in brain().project_members(actor.id, p.id))))
                except BrainForbidden:
                    hidden += 1
            if hidden and not bars:
                raise DataError("out_of_scope", "Brain does not open these projects for you.")
    except BrainForbidden as error:
        raise DataError("out_of_scope", "Brain does not open this project for you.") from error
    except (BrainError, BrainUnavailable) as error:
        raise DataError("data_unavailable", "Work figures come from Brain, which did not answer.") from error
    out = {"kind": "bar", "unit": "count", "selectable": False, "title": tile["title"],
           "rows": [{"label": n, "value": v} for n, v in sorted(bars, key=lambda b: (-b[1], b[0]))],
           "note": "Live from Brain, as you may read it." + (" Some projects are outside your access." if hidden else "")}
    return out
