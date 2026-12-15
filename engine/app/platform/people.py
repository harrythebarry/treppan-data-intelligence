"""From who a person is (a token, the development header, or a job's stored person) to an Actor.

Three hooks, each set once at start-up by the module that owns the answer:

- `set_actor_builder(fn)`: Identity -> Actor. `figures-access` plugs in roles and mappings here.
  The default fails closed: a token person gets full scope only for a group position, no
  levels, and only the parts their Brain permissions open.
- `set_preview_builder(fn)`: (admin Actor, role id) -> Actor | None, for X-Data-Preview-As.
- `set_people_source(fn)`: person id -> Identity | mapping | None, for jobs that run later as a
  person. The Brain client (`app/brain`) registers it; until then the dev seed answers.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Literal

from app.platform.actor import (
    DOMAINS,
    PERMISSION_PARTS,
    Actor,
    Position,
    ScopeGrant,
    no_access,
    system_actor,
)

Source = Literal["token", "dev", "job"]


@dataclass(frozen=True)
class Identity:
    """What Brain (or the dev seed) says about a person; the actor builder turns it into access."""

    id: str
    name: str = ""
    title: str = ""
    positions: tuple[Position, ...] = ()
    perms: frozenset[str] = frozenset()
    source: Source = "token"
    extra: Mapping = field(default_factory=dict)

    @classmethod
    def from_claims(cls, claims: Mapping, source: Source = "token") -> Identity:
        """From token claims (sub, name, title, pos, perms) or a people-source mapping
        (id, name, title, positions, perms)."""
        positions = claims.get("pos", claims.get("positions")) or []
        if not isinstance(positions, list | tuple):
            raise ValueError("positions must be a list")
        perms = claims.get("perms") or []
        if not isinstance(perms, list | tuple | set | frozenset) or not all(
                isinstance(p, str) for p in perms):
            raise ValueError("perms must be a list of strings")
        person_id = claims.get("sub", claims.get("id"))
        if not isinstance(person_id, str) or not person_id:
            raise ValueError("a person has an id")
        return cls(id=person_id, name=str(claims.get("name") or ""),
                   title=str(claims.get("title") or ""),
                   positions=tuple(Position.from_claim(p) for p in positions),
                   perms=frozenset(perms), source=source)


ActorBuilder = Callable[[Identity], Actor]
PreviewBuilder = Callable[[Actor, str], "Actor | None"]
PeopleSource = Callable[[str], "Identity | Mapping | None"]

# Parts that no Brain permission opens; the dev seed gives them to every persona.
OPEN_PARTS = frozenset({"boards", "lens", "evidence"})
# What each seeded persona holds in Brain, for dev sign-in. Everyone may open rooms.
DEV_PERMISSIONS = {
    "ceo": {"databoards:publish", "datalens:manage", "evidence:playbooks", "data.kpis:certify"},
    "cfo": {"databoards:publish", "datalens:manage", "evidence:playbooks", "data.kpis:certify"},
    "finance_manager": {"databoards:publish", "datalens:manage", "evidence:playbooks",
                        "data.kpis:certify"},
    "financial_controller": {"databoards:publish", "data.kpis:certify"},
    "data_admin": {"data.access:manage", "data.connections:manage"},
}
DEV_BASE_PERMISSIONS = {"datarooms:open"}


def parts_from_perms(perms) -> frozenset[str]:
    return frozenset(PERMISSION_PARTS[p] for p in perms if p in PERMISSION_PARTS)


def default_actor(identity: Identity) -> Actor:
    """The kernel's own answer, before roles and mappings exist. Fails closed."""
    if identity.source == "dev":
        return dev_actor(identity)
    group = any(p.at == "group" for p in identity.positions)
    return Actor(id=identity.id, name=identity.name, title=identity.title, kind="person",
                 positions=identity.positions, scope="*" if group else (),
                 levels={d: "none" for d in DOMAINS}, parts=parts_from_perms(identity.perms),
                 perms=identity.perms)


def dev_actor(identity: Identity) -> Actor:
    """A seeded persona as an actor: its businesses and projects as grants, every domain at
    export (the engine's behaviour before levels), and the parts its seeded permissions open."""
    from app.identity import personas

    row = personas().get(identity.id)
    if row is None:
        return no_access(identity.id)
    return Actor(id=identity.id, name=identity.name or row["name"],
                 title=identity.title or row.get("title") or "", kind="person",
                 positions=identity.positions, scope=persona_scope(row),
                 levels={d: "export" for d in DOMAINS},
                 parts=OPEN_PARTS | parts_from_perms(identity.perms), perms=identity.perms)


def persona_scope(row: Mapping):
    businesses, projects = row.get("businesses"), row.get("projects")
    if businesses is None and projects is None:
        return "*"
    if businesses is None:
        # A project list with every business: only reachable with hand-edited seed rows.
        return ()
    return tuple(ScopeGrant(b, None if projects is None else tuple(projects))
                 for b in businesses)


def dev_identity(persona_id: str) -> Identity | None:
    """The seeded persona as Brain would describe it, or None when there is no such persona."""
    from app.identity import personas

    row = personas().get(persona_id)
    if row is None:
        return None
    if row.get("businesses") is None and row.get("projects") is None:
        positions = (Position("dev:" + persona_id, "group", None),)
    elif row.get("projects") is not None:
        positions = tuple(Position("dev:" + persona_id, "project", p) for p in row["projects"])
    else:
        positions = tuple(Position("dev:" + persona_id, "company", b) for b in row["businesses"])
    perms = DEV_BASE_PERMISSIONS | DEV_PERMISSIONS.get(persona_id, set())
    return Identity(id=persona_id, name=row["name"], title=row.get("title") or "",
                    positions=positions, perms=frozenset(perms), source="dev")


# -- hooks --------------------------------------------------------------------------------
_hooks: dict[str, Callable | None] = {"actor": None, "preview": None, "people": None}


def set_actor_builder(fn: ActorBuilder | None) -> None:
    _hooks["actor"] = fn


def set_preview_builder(fn: PreviewBuilder | None) -> None:
    _hooks["preview"] = fn


def set_people_source(fn: PeopleSource | None) -> None:
    _hooks["people"] = fn


def build_actor(identity: Identity) -> Actor:
    builder = _hooks["actor"] or default_actor
    actor = builder(identity)
    if not isinstance(actor, Actor):
        raise TypeError("the actor builder must return an Actor")
    return actor


def preview_actor(actor: Actor, role_id: str) -> Actor | None:
    """The actor as role_id would be, or None when previewing is not available. It is nobody in
    particular: what is the viewer's own is not in the preview."""
    builder = _hooks["preview"]
    if builder is None:
        return None
    previewed = builder(actor, role_id)
    if previewed is None:
        return None
    from dataclasses import replace

    return replace(previewed, id=f"preview:{role_id}", viewer=actor.id, name=actor.name,
                   title=actor.title, previewing=role_id)


def actor_for_person(person_id: str) -> Actor:
    """The actor a job runs as: re-derived now from who the person is, never a stored scope.
    System actor names give system actors; an unknown person gets no access."""
    from app.config import settings

    if person_id.startswith("system:"):
        return system_actor(person_id)
    if settings().auth_mode == "dev":
        identity = dev_identity(person_id)
        if identity is not None:
            return build_actor(identity)
    source = _hooks["people"]
    if source is not None:
        found = source(person_id)
        identity = identity_from_source(person_id, found)
        if identity is not None:
            return build_actor(identity)
    return no_access(person_id)


def identity_from_source(person_id: str, found) -> Identity | None:
    """What a people source answered, as an Identity: an Identity, a mapping like the token
    claims, or an object with `positions` and `perms` (app.brain's `Positions`). A person Brain
    marks inactive, or does not know, is None."""
    if found is None or getattr(found, "active", True) is False:
        return None
    if isinstance(found, Mapping) and found.get("active", True) is False:
        return None
    if isinstance(found, Identity):
        return found
    if isinstance(found, Mapping):
        return Identity.from_claims({"id": person_id, **found}, source="job")
    positions = tuple(p if isinstance(p, Position) else Position(
        role=str(p.role), at=str(p.at), ref=None if p.ref is None else str(p.ref))
        for p in getattr(found, "positions", ()))
    return Identity(id=person_id, name=str(getattr(found, "name", "") or ""),
                    title=str(getattr(found, "title", "") or ""), positions=positions,
                    perms=frozenset(getattr(found, "perms", ()) or ()), source="job")
