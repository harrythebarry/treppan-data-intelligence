"""The figure a task is tied to: what is read, over which rows and dates, and whether it met its target.

The rows are fixed to those of the person who raised it, so the figure never depends on who looks later. A task from a
signal about a month keeps that month's dates; any other follows the KPI as people see it (the year to date of a flow)."""

from __future__ import annotations

import calendar
from collections.abc import Mapping
from datetime import date
from decimal import Decimal

from app.modules.figures import service as figures
from app.modules.figures.domains import (
    at_level,
    domains_of_measures,
    reading_scope,
    rows_open,
    tracked_opens,
)
from app.platform.actor import Actor, ScopeGrant, acting_as, covers, system_actor
from app.platform.errors import DataError
from app.semantic_model import measure_states, measure_value, period_label


def freeze(actor: Actor, pub, kpi: str, slice_: str, month: str | None = None) -> tuple[str, dict]:
    """(the slice's name, the request read on every load). Refused unless the person sees the figure there. "Group" for
    somebody who sees one company or one project is that company or project, by its name."""
    name, page, place = figures.locate(pub, slice_)
    level = figures.level_on(actor, kpi, place, name)
    if level is None:
        raise DataError("out_of_scope", "This figure is outside your access.")
    with acting_as(actor), at_level(level):
        rows = reading_scope(domains_of_measures([kpi]))
    if place is None and rows != "*" and len(rows) == 1:
        only = rows[0]
        if only.projects is None or len(only.projects) == 1:
            name, page, place = figures.locate(pub, only.projects[0] if only.projects else only.business)
    request = {"page": page, "scope": "*" if rows == "*" else [g.as_dict() for g in rows],
               "period": figures.default_period(figures._model(pub).measures[kpi])}
    if month:
        year, number = map(int, month.split("-"))
        request |= {"period": None, "date_from": f"{month}-01",
                    "date_to": f"{month}-{calendar.monthrange(year, number)[1]:02d}"}
    return name, request


def when(request: Mapping) -> str | None:
    """The period the figure is read for, in words: a month's collections and the year's are both right and differ."""
    return period_label(request.get("period") or (request.get("date_from") or "")[:7])


def scope_of(request: Mapping):
    raw = request["scope"]
    return raw if raw == "*" else tuple(
        ScopeGrant(g["business"], None if g.get("projects") is None else tuple(g["projects"])) for g in raw)


def read(pub, kpi: str, request: Mapping) -> float | None:
    """The figure on a load, as the organisation records it."""
    day = {k: date.fromisoformat(request[k]) for k in ("date_from", "date_to") if request.get(k)}
    page = dict(request["page"])
    if request.get("period"):
        page["period"] = request["period"]
    with acting_as(system_actor("system:verify")):
        value, _ = measure_value(pub, kpi, None, page, scope=scope_of(request), **day)
    return None if value is None else float(value)


def met(op: str, target, value) -> bool:
    if value is None:
        return False
    value, target = Decimal(str(value)), Decimal(str(target))
    return value >= target if op == "gte" else value <= target


def verdict(pub, kpi: str, op: str, target, value) -> str:
    if value is None or (measure_states(pub).get(kpi) or {}).get("state") == "under_review":
        return "under_review"
    return "met" if met(op, target, value) else "not_met"


def rows_of(pub, link: Mapping):
    """The rows a task's figure is read on: its place, or for the group everything its raiser could see."""
    place = figures.locate(pub, link["slice"])[2]
    return scope_of(link["request"]) if place is None else (place,)


def opens(actor: Actor, pub, link: Mapping, tied: bool) -> bool:
    """Whether a person may see a task's figure: View on its domain over every row of it, or the tracked exception. A
    place or a figure the load no longer has opens to nobody."""
    try:
        domains, rows = domains_of_measures([link["kpi"]]), rows_of(pub, link)
    except DataError:
        return False
    return covers(rows_open(actor, domains), rows) or tracked_opens(actor, domains, rows, tied and not actor.previewing)
