"""Where a board can be published, who belongs there, and who may publish there.

A place is a department, a company or the group. A person belongs to a department when they hold a position at it or on
one of its projects, and to a company when they hold one at it, at one of its departments or on one of its projects.
Everybody belongs to the group. A group position is not a position in every department: a board published to a
department is seen only there.

Brain owns the organisation. Without it only a position held at the very place counts, so nothing opens by mistake.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Iterable

from app.brain import BrainError, BrainUnavailable, brain
from app.brain.schemas import Org
from app.modules.access import service as access
from app.modules.figures import service as figures
from app.platform.actor import Actor, Position
from app.platform.errors import DataError
from app.platform.people import actor_for_person

logger = logging.getLogger(__name__)

PUBLISHED = ("department", "company", "group")
ORG_SECONDS = 60
MOST_PEOPLE = 300
_org: dict = {"port": None, "at": 0.0, "value": None}
EMPTY = Org(companies=(), departments=(), projects=())


def org() -> Org:
    """Brain's companies, departments and projects, kept for a minute. Empty when Brain is away."""
    port = brain()
    if _org["port"] is port and _org["value"] is not None and time.monotonic() - _org["at"] < ORG_SECONDS:
        return _org["value"]
    try:
        value = port.org()
    except (BrainError, BrainUnavailable):
        logger.warning('{"event": "boards_org_unavailable"}')
        return EMPTY
    _org.update(port=port, at=time.monotonic(), value=value)
    return value


def forget_org() -> None:
    _org.update(port=None, at=0.0, value=None)


def brain_answers() -> bool:
    try:
        brain().meta()
        return True
    except (BrainError, BrainUnavailable):
        return False


def name_of(scope: str, ref: str | None) -> str:
    """The place in words. Several companies have an "Operations" department: those say whose they are."""
    if scope == "group":
        return "The group"
    rows = org().departments if scope == "department" else org().companies
    place = next((r for r in rows if r.id == ref), None)
    if place is None:
        return ref or ""
    if scope == "department" and sum(r.name == place.name for r in rows) > 1:
        return f"{place.name}, {name_of('company', place.company_id)}"
    return place.name


def company_of(scope: str, ref: str | None) -> str | None:
    if scope == "company":
        return ref
    rows = org().departments if scope == "department" else org().projects
    return next((r.company_id for r in rows if r.id == ref), None)


def department_of(project_id: str | None) -> str | None:
    return next((p.department_id for p in org().projects if p.id == project_id), None)


def belongs(positions: Iterable[Position], scope: str, ref: str | None) -> bool:
    if scope == "group":
        return True
    for p in positions:
        if p.at == scope and p.ref == ref:
            return True
        if scope == "department" and p.at == "project" and department_of(p.ref) == ref:
            return True
        if scope == "company" and p.at in ("department", "project") and company_of(p.at, p.ref) == ref:
            return True
    return False


def places_of(positions: Iterable[Position]) -> set[tuple[str, str]]:
    """Every place these positions belong to, as (scope, ref or '')."""
    out = {("group", "")}
    for p in positions:
        if p.at == "project":
            if (d := department_of(p.ref)):
                out.add(("department", d))
        elif p.at == "department":
            out.add(("department", p.ref))
        if p.at != "group" and (c := company_of(p.at, p.ref)):
            out.add(("company", c))
    return out


def _covers(position: Position, scope: str, ref: str | None) -> bool:
    """Whether a position stands at or above a place (the level it may publish at)."""
    if position.at == "group":
        return True
    if position.at == "company":
        return scope in ("company", "department") and company_of(scope, ref) == position.ref
    return position.at == "department" and scope == "department" and position.ref == ref


def may_publish(actor: Actor, scope: str, ref: str | None, roles=None) -> bool:
    """The `publish` part, held at that level: by the role of a position standing there or above, or by Brain's
    permission together with such a position."""
    if not actor.has("publish"):
        return False
    by_permission = "databoards:publish" in actor.perms
    if not by_permission:
        roles = roles or access.read_state()[0]
    for p in actor.positions:
        if not _covers(p, scope, ref):
            continue
        if by_permission:
            return True
        role = roles.get(p.role)
        if role and "publish" in role.parts and access.within_reach(p, role):
            return True
    return False


def ensure_may_publish(actor: Actor, scope: str, ref: str | None) -> None:
    if scope not in PUBLISHED or (scope == "group") != (ref is None):
        raise DataError("invalid", "Choose a department, a company or the group.")
    if not may_publish(actor, scope, ref):
        raise DataError("forbidden", "Your role does not publish there.")
    if scope != "group" and name_of(scope, ref) == ref:
        raise DataError("not_found", "No such department or company.")


def open_places(actor: Actor) -> list[dict]:
    """Where the person may publish, the group first."""
    roles = access.read_state()[0]
    found = [("group", None, "The group")]
    found += [("company", c.id, c.name) for c in org().companies]
    found += [("department", d.id, name_of("department", d.id)) for d in org().departments]
    return [{"scope": s, **({"ref": r} if r else {}), "name": n} for s, r, n in found if may_publish(actor, s, r, roles)]


def members(actor: Actor, scope: str, ref: str | None) -> dict[str, str]:
    """People who belong to a place, id to name: those who have opened the app, and the members of its projects that
    Brain lets this person read. Brain has no list of a department's members, so this is who is known, not everybody."""
    out = {}
    for row in access.known_people():
        if belongs(access.positions_of(row), scope, ref):
            out[row["id"]] = row["name"]
    for p in org().projects:
        if len(out) >= MOST_PEOPLE:
            break
        if p.archived or (scope == "department" and p.department_id != ref) or (
                scope == "company" and p.company_id != ref):
            continue
        try:
            out.update({m.person_id: m.name for m in brain().project_members(actor.id, p.id)})
        except (BrainError, BrainUnavailable):
            continue
    return out


def audience(actor: Actor, scope: str, ref: str | None, widgets: list[dict]) -> dict:
    """Who would see a board there, and how many of them none of its finance figures. Counted as each person, with
    their own levels and rows."""
    people = members(actor, scope, ref)
    blind, closed_app = 0, 0
    for person_id in list(people)[:MOST_PEOPLE]:
        reader = actor_for_person(person_id)
        if not reader.has("boards"):
            closed_app += 1
        elif widgets and not any(figures.widget_visible(reader, w) for w in widgets):
            blind += 1
    return {"members": len(people) - closed_app, "noFinance": blind, "withoutBoards": closed_app,
            "basis": "People who have opened the app, and members of its projects"}
