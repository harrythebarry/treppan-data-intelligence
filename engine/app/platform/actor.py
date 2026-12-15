"""Who is asking: one Actor for every check in the engine (docs/ARCHITECTURE.md section 3.2).

The actor is held in a context variable for the length of a request or a job. Nothing here has
a default person: with no actor set, `current_actor()` raises `unauthenticated`.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable, Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field, replace
from types import MappingProxyType
from typing import Literal

DOMAINS = ("cash", "receivables", "payables", "vat", "close", "projects", "sales", "profit",
           "work")
LEVELS = ("none", "tracked", "view", "export")
PARTS = ("boards", "publish", "lens", "lensManage", "rooms", "evidence", "playbooks", "admin",
         "certify", "sources")
# Brain permission strings and the part each opens (section 4, "Parts and permissions").
PERMISSION_PARTS = {
    "databoards:publish": "publish",
    "datalens:manage": "lensManage",
    "datarooms:open": "rooms",
    "evidence:playbooks": "playbooks",
    "data.access:manage": "admin",
    "data.kpis:certify": "certify",
    "data.connections:manage": "sources",
}
POSITION_LEVELS = ("group", "company", "department", "project")
SYSTEM_ACTORS = ("system:lens", "system:verify", "system:schedule")

Kind = Literal["person", "system", "service"]


@dataclass(frozen=True)
class Position:
    role: str
    at: str
    ref: str | None = None

    def __post_init__(self):
        if self.at not in POSITION_LEVELS:
            raise ValueError(f"unknown position level {self.at!r}")
        if not isinstance(self.role, str) or not self.role:
            raise ValueError("a position needs a role")

    @classmethod
    def from_claim(cls, item: Mapping) -> Position:
        ref = item.get("ref")
        return cls(role=str(item["role"]), at=str(item["at"]),
                   ref=None if ref is None else str(ref))

    def as_dict(self) -> dict:
        return {"role": self.role, "at": self.at, "ref": self.ref}


@dataclass(frozen=True)
class ScopeGrant:
    business: str                     # a data business (the catalogue's name)
    projects: tuple[str, ...] | None  # None = every project of the business

    def __post_init__(self):
        if not self.business:
            raise ValueError("a grant names a business")
        if self.projects is not None:
            object.__setattr__(self, "projects", tuple(sorted(set(self.projects))))

    def as_dict(self) -> dict:
        return {"business": self.business,
                "projects": None if self.projects is None else list(self.projects)}

    def covers(self, other: ScopeGrant) -> bool:
        if self.business != other.business:
            return False
        if self.projects is None:
            return True
        return other.projects is not None and set(other.projects) <= set(self.projects)


Scope = tuple[ScopeGrant, ...] | Literal["*"]


def _frozen_levels(levels: Mapping[str, str] | None) -> Mapping[str, str]:
    values = {d: "none" for d in DOMAINS}
    for domain, level in (levels or {}).items():
        if domain not in DOMAINS:
            raise ValueError(f"unknown domain {domain!r}")
        if level not in LEVELS:
            raise ValueError(f"unknown level {level!r}")
        values[domain] = level
    return MappingProxyType(values)


def _frozen_opens(opens, levels: Mapping[str, str], scope: Scope) -> Mapping:
    """Scopes per domain and level, each level including the rows of the levels above it."""
    result = {}
    if unknown := set(opens or {}) - set(DOMAINS):
        raise ValueError(f"unknown domains {sorted(unknown)}")
    for domain in DOMAINS:
        given = {levels[domain]: scope} if opens is None else dict(opens.get(domain) or {})
        if unknown := set(given) - set(LEVELS):
            raise ValueError(f"unknown levels {sorted(unknown)}")
        rows: Scope = ()
        by_level = {}
        for level in reversed(LEVELS[1:]):
            rows = union(rows, given.get(level, ()))
            by_level[level] = rows
        result[domain] = MappingProxyType(by_level)
    return MappingProxyType(result)


@dataclass(frozen=True)
class Actor:
    id: str
    name: str
    title: str
    kind: Kind
    positions: tuple[Position, ...] = ()
    scope: Scope = ()
    levels: Mapping[str, str] = field(default_factory=dict)
    parts: frozenset[str] = frozenset()
    previewing: str | None = None
    perms: frozenset[str] = frozenset()
    # domain -> level -> the rows open at that level (docs/ARCHITECTURE.md section 4, "Levels and
    # rows go together"). Left out, every level held applies to the whole scope.
    opens: Mapping[str, Mapping[str, Scope]] | None = None
    # Who is really asking, when `id` is not theirs: a preview has an id of its own, so that nothing
    # kept by person (boards, rooms, tasks, follows, questions) is the viewer's in it.
    viewer: str | None = None

    def __post_init__(self):
        if self.kind not in ("person", "system", "service"):
            raise ValueError(f"unknown actor kind {self.kind!r}")
        if not self.id:
            raise ValueError("an actor has an id")
        object.__setattr__(self, "positions", tuple(self.positions))
        if self.scope != "*":
            object.__setattr__(self, "scope", normalise_grants(self.scope))
        unknown = set(self.parts) - set(PARTS)
        if unknown:
            raise ValueError(f"unknown parts {sorted(unknown)}")
        object.__setattr__(self, "parts", frozenset(self.parts))
        object.__setattr__(self, "perms", frozenset(self.perms))
        object.__setattr__(self, "levels", _frozen_levels(self.levels))
        object.__setattr__(self, "opens", _frozen_opens(self.opens, self.levels, self.scope))

    # -- questions every check asks -----------------------------------------------------
    @property
    def asked_by(self) -> str:
        """The person behind the request, for the audit and the log."""
        return self.viewer or self.id

    @property
    def is_person(self) -> bool:
        return self.kind == "person"

    def level(self, domain: str) -> str:
        """The highest level held anywhere: a summary for the app, never a check."""
        if domain not in DOMAINS:
            raise ValueError(f"unknown domain {domain!r}")
        return self.levels[domain]

    def scope_for(self, domain: str, minimum: str = "view") -> Scope:
        """The rows of a domain open to the actor at `minimum` or above."""
        if domain not in DOMAINS:
            raise ValueError(f"unknown domain {domain!r}")
        if minimum not in LEVELS:
            raise ValueError(f"unknown level {minimum!r}")
        return self.scope if minimum == "none" else self.opens[domain][minimum]

    def at_least(self, domain: str, minimum: str) -> bool:
        """Whether the domain is open at `minimum` on any row at all."""
        return minimum == "none" or self.scope_for(domain, minimum) != ()

    def has(self, part: str) -> bool:
        if part not in PARTS:
            raise ValueError(f"unknown part {part!r}")
        return part in self.parts

    @property
    def full_scope(self) -> bool:
        return self.scope == "*"

    @property
    def grants_setting(self) -> str:
        return grants_setting(self.scope)

    @property
    def scope_hash(self) -> str:
        return scope_hash(self.scope)

    @property
    def access_hash(self) -> str:
        """Everything that decides what this person may open: their positions, their parts, and the rows of each level."""
        held = {"scope": self.grants_setting, "parts": sorted(self.parts), "positions": sorted(map(repr, self.positions)),
                "levels": sorted(self.levels.items()),
                "opens": {d: {level: grants_setting(rows) for level, rows in by.items()} for d, by in self.opens.items()}}
        return hashlib.sha256(json.dumps(held, sort_keys=True).encode()).hexdigest()[:16]

    def with_scope(self, scope: Scope) -> Actor:
        """The actor cut to `scope`: every domain is narrowed with it, and nothing widens."""
        return replace(self, scope=intersect(self.scope, scope), opens={
            d: {level: intersect(rows, scope) for level, rows in by_level.items()}
            for d, by_level in self.opens.items()})


def normalise_grants(grants: Iterable) -> tuple[ScopeGrant, ...]:
    """Grants from ScopeGrant objects or {"business", "projects"} mappings, merged per business."""
    merged: dict[str, set[str] | None] = {}
    for grant in grants:
        if not isinstance(grant, ScopeGrant):
            projects = grant.get("projects")
            grant = ScopeGrant(str(grant["business"]),
                               None if projects is None else tuple(map(str, projects)))
        if grant.business in merged and merged[grant.business] is None:
            continue
        if grant.projects is None:
            merged[grant.business] = None
        else:
            merged.setdefault(grant.business, set()).update(grant.projects)
    return tuple(ScopeGrant(b, None if p is None else tuple(p))
                 for b, p in sorted(merged.items()))


def union(a: Scope, b: Scope) -> Scope:
    """The rows either scope covers."""
    return "*" if "*" in (a, b) else normalise_grants([*a, *b])


def intersect(a: Scope, b: Scope) -> Scope:
    """The rows both scopes cover."""
    if a == "*":
        return b if b == "*" else normalise_grants(b)
    if b == "*":
        return normalise_grants(a)
    other = {g.business: g.projects for g in normalise_grants(b)}
    both = []
    for grant in normalise_grants(a):
        if grant.business not in other:
            continue
        theirs = other[grant.business]
        if grant.projects is None or theirs is None:
            projects = theirs if grant.projects is None else grant.projects
        else:
            projects = tuple(set(grant.projects) & set(theirs))
        if projects is None or projects:
            both.append(ScopeGrant(grant.business, projects))
    return normalise_grants(both)


def grants_setting(scope: Scope) -> str:
    """The value of `syncra.grants` for the views: '*' or a JSON list of grants."""
    if scope == "*":
        return "*"
    return json.dumps([g.as_dict() for g in normalise_grants(scope)], separators=(",", ":"),
                      sort_keys=True)


def scope_from_setting(value) -> Scope:
    """The inverse of grants_setting; also reads a stored list of grant mappings."""
    if value == "*":
        return "*"
    if isinstance(value, str):
        value = json.loads(value) if value else []
    return normalise_grants(value or [])


def scope_hash(scope: Scope) -> str:
    return hashlib.sha256(grants_setting(scope).encode()).hexdigest()[:16]


def covers(reader: Scope, stored: Scope) -> bool:
    """Whether a reader's scope covers a scope something was computed under."""
    if reader == "*":
        return True
    if stored == "*":
        return False
    reader, stored = normalise_grants(reader), normalise_grants(stored)
    return all(any(r.covers(s) for r in reader) for s in stored)


def grants_from_legacy(scope: Mapping) -> Scope:
    """The engine's earlier scope dict ({allowed_businesses, allowed_projects}, '|'-joined or
    '*') as grants. Kept so stored task requests and old call sites keep working."""
    if "grants" in scope:
        return scope_from_setting(scope["grants"])
    businesses = scope.get("allowed_businesses") or ""
    projects = scope.get("allowed_projects") or ""
    if businesses == "*" and projects == "*":
        return "*"
    if businesses == "*":
        raise ValueError("a project scope needs its businesses named")
    names = [b for b in businesses.split("|") if b]
    codes = None if projects == "*" else tuple(p for p in projects.split("|") if p)
    return normalise_grants(ScopeGrant(b, codes) for b in names)


def legacy_view(scope: Scope) -> dict:
    """The earlier scope dict for call sites that still read it, plus the grants."""
    if scope == "*":
        return {"grants": "*", "allowed_businesses": "*", "allowed_projects": "*"}
    grants = normalise_grants(scope)
    projects = sorted({p for g in grants for p in (g.projects or ())})
    return {"grants": grants_setting(grants),
            "allowed_businesses": "|".join(g.business for g in grants),
            "allowed_projects": "*" if grants and all(g.projects is None for g in grants)
            else "|".join(projects)}


# -- system actors ------------------------------------------------------------------------
def system_actor(name: str) -> Actor:
    """A reserved actor that reads with full scope for jobs. It never serves a request."""
    if name not in SYSTEM_ACTORS:
        raise ValueError(f"unknown system actor {name!r}")
    return Actor(id=name, name=name.split(":", 1)[1].title(), title="System", kind="system",
                 scope="*", levels={d: "export" for d in DOMAINS})


def no_access(person_id: str, name: str = "Unknown person") -> Actor:
    """A person the engine cannot place: signed in, sees nothing, may do nothing."""
    return Actor(id=person_id, name=name, title="", kind="person")


# -- the current actor --------------------------------------------------------------------
_actor: ContextVar[Actor | None] = ContextVar("data_actor", default=None)


# The domains read since the actor was set, each with the rows read: what a stored result
# records beside its scope (app/platform/results.py). One dict per request or job, shared with
# the threads that work for it.
_reads: ContextVar[dict[str, Scope] | None] = ContextVar("data_reads", default=None)


def record_read(domains: Iterable[str], scope: Scope) -> None:
    """Called at the SQL boundary: these domains were read with this scope."""
    reads = _reads.get()
    if reads is None:
        _reads.set(reads := {})
    for domain in domains:
        reads[domain] = union(reads.get(domain, ()), scope)


def current_reads() -> dict[str, Scope]:
    return dict(_reads.get() or {})


def current_actor() -> Actor:
    """The actor of this request or job. Raises `unauthenticated` when there is none."""
    actor = _actor.get()
    if actor is None:
        from app.platform.errors import DataError

        raise DataError("unauthenticated", "Sign in to continue.")
    return actor


def optional_actor() -> Actor | None:
    return _actor.get()


def set_actor(actor: Actor | None):
    """Begin acting as somebody: a request or a job. What was read before is not theirs."""
    _reads.set({})
    return _actor.set(actor)


def reset_actor(token) -> None:
    _actor.reset(token)


@contextmanager
def acting_as(actor: Actor):
    """Run a block as an actor: a job as its person, a system task as a system actor."""
    token = _actor.set(actor)
    try:
        yield actor
    finally:
        _actor.reset(token)
