"""The data domain of every catalogue measure and analytics view (context/domains.yaml), and the
level gate that every figure read passes."""

from __future__ import annotations

from collections.abc import Iterable
from contextlib import contextmanager
from contextvars import ContextVar
from functools import lru_cache

import yaml

from app.platform.actor import (
    DOMAINS,
    LEVELS,
    Actor,
    Scope,
    covers,
    current_actor,
    grants_from_legacy,
    intersect,
)
from app.platform.errors import DataError


@lru_cache
def _table() -> dict:
    from app.config import settings

    path = settings().context_registry.parent / "domains.yaml"
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    measures = {}
    for domain, ids in (raw.get("domains") or {}).items():
        if domain not in DOMAINS:
            raise ValueError(f"domains.yaml names an unknown domain {domain!r}")
        for measure in ids or []:
            if measure in measures:
                raise ValueError(f"{measure} is in two domains")
            measures[measure] = domain
    views = {v: tuple(ds) for v, ds in (raw.get("views") or {}).items()}
    for ds in views.values():
        if any(d not in DOMAINS for d in ds):
            raise ValueError("domains.yaml gives a view an unknown domain")
    return {"measures": measures, "views": views}


def domain_of(measure_id: str) -> str:
    """The measure's domain. A measure with none is refused: it cannot be shown to anyone."""
    domain = _table()["measures"].get(measure_id)
    if domain is None:
        raise DataError("not_found", "That figure is not in the catalogue.")
    return domain


def measure_domains() -> dict[str, str]:
    return dict(_table()["measures"])


def view_domains() -> dict[str, tuple[str, ...]]:
    return dict(_table()["views"])


# -- the gate --------------------------------------------------------------------------------
# Every figure is computed by the compiler (`app.semantic_model`) and read at the SQL boundary
# (`app.query.execute_query`). Both ask here which rows the current actor may read, so nothing
# above them can forget to. The level asked for is `view` unless the caller says otherwise:
# `at_level("export")` around an export or a download, `at_level("tracked")` only in the figures
# service, around the one figure of a task it has already matched.
OUTSIDE = "Your role does not open these figures."
_minimum: ContextVar[str] = ContextVar("figures_minimum", default="view")


@contextmanager
def at_level(minimum: str):
    """Read what runs in this block at `minimum`: 'export' for anything that leaves the app."""
    if minimum not in LEVELS[1:]:
        raise ValueError(f"unknown level {minimum!r}")
    token = _minimum.set(minimum)
    try:
        yield
    finally:
        _minimum.reset(token)


def minimum_level() -> str:
    return _minimum.get()


def domains_of_measures(measures: Iterable[str]) -> tuple[str, ...]:
    return tuple(dict.fromkeys(domain_of(m) for m in measures))


def domains_of_views(views: Iterable[str]) -> tuple[str, ...]:
    """Every domain of every view. A view with none is refused: it cannot be shown to anyone."""
    table, found = _table()["views"], []
    for view in views:
        if view not in table:
            raise DataError("out_of_scope", "These figures are outside your access.")
        found.extend(table[view])
    return tuple(dict.fromkeys(found))


def rows_open(actor: Actor, domains: Iterable[str], minimum: str = "view") -> Scope:
    """The rows every one of these domains is open on, for this actor, at `minimum`. Empty when
    there are none. A system actor reads with its whole scope."""
    rows: Scope = actor.scope
    if actor.kind == "system":
        return rows
    for domain in domains:
        rows = intersect(rows, actor.scope_for(domain, minimum))
    return rows


def tracked_opens(actor: Actor, domains: Iterable[str], place: Scope | None, tied: bool) -> bool:
    """The tracked exception, the same for every API: the task must tie the person to the figure (`tied`), and the
    domain must be open to them at Tracked over every row of it. A task never reaches outside a person's rows. `place`
    None is the group: whatever those rows are, if any."""
    rows = rows_open(actor, domains, "tracked")
    return tied and (rows != () if place is None else covers(rows, place))


def reading_scope(domains: Iterable[str], within=None) -> Scope:
    """The scope the current actor reads these domains with, at the level of the block. `within`
    narrows it further (a scope, or the engine's earlier scope dict) and never widens it."""
    actor = current_actor()
    domains = tuple(domains)
    if not domains:
        raise DataError("out_of_scope", OUTSIDE)
    rows = rows_open(actor, domains, minimum_level())
    if within is not None:
        rows = intersect(rows, grants_from_legacy(within) if isinstance(within, dict) else within)
    if rows == () and actor.kind != "system":
        raise DataError("out_of_scope", OUTSIDE)
    return rows


# -- asking before reading -------------------------------------------------------------------
def opens_measures(actor: Actor, measures: Iterable[str], minimum: str = "view") -> bool:
    """Whether the actor can read these measures together on any row."""
    return actor.kind == "system" or rows_open(actor, domains_of_measures(measures),
                                               minimum) != ()


def opens_whole(actor: Actor, measures: Iterable[str]) -> bool:
    """Whether the actor may see an organisation-wide total of these measures (a control, a lens
    run). With no measure named, nothing says what it totals: every domain must be open."""
    domains = domains_of_measures(measures) or DOMAINS
    return rows_open(actor, domains) == "*"


def sees_measure(actor: Actor, measure_id: str) -> bool:
    """View or export on the measure's domain (the tracked exception is the figures service's)."""
    return opens_measures(actor, [measure_id])


def require_views(actor: Actor, views: Iterable[str], minimum: str = "view") -> None:
    """Refuse unless every domain of every view is open at `minimum` on some row."""
    if actor.kind != "system" and rows_open(actor, domains_of_views(views), minimum) == ():
        raise DataError("out_of_scope", OUTSIDE)


def require_measures(actor: Actor, measures: Iterable[str], minimum: str = "view") -> None:
    """The same, by measure."""
    if not opens_measures(actor, measures, minimum):
        raise DataError("out_of_scope", OUTSIDE)
