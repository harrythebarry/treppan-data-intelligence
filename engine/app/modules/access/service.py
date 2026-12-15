"""Who may see which figures: roles against domains, mappings of Brain's organisation to the
data, and the actor every request runs as (docs/ARCHITECTURE.md section 4).

- **Scope (rows):** each of the token's positions is mapped to data through di.mappings: a
  group position sees everything; a company, department or project position sees the
  businesses and project codes it is mapped to. A position wider than its role's reach, an
  unknown role, or an unmapped place grants nothing.
- **Levels (figures):** a role holds one level per domain (di.role_grants); a person's level
  is the highest among the roles they hold.
- **Parts:** a part is open when a role the person holds grants it, or when the Brain
  permission that opens it is held (section 4, "Parts and permissions").

The actor builder and the preview builder are plugged into the kernel at import
(`app.platform.people`). Development personas (AUTH_MODE=dev) keep the kernel's seeded access.
"""

from __future__ import annotations

import hashlib
import json
import re
import time
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, replace
from functools import lru_cache
from pathlib import Path

import yaml
from sqlalchemy import text

from app.db import engine
from app.platform import audit
from app.platform.actor import (
    DOMAINS,
    LEVELS,
    PARTS,
    PERMISSION_PARTS,
    Actor,
    Position,
    ScopeGrant,
    acting_as,
    intersect,
    normalise_grants,
    system_actor,
    union,
)
from app.platform.errors import DataError
from app.platform.people import (
    Identity,
    default_actor,
    set_actor_builder,
    set_preview_builder,
)

from .settings import access_settings

SEED_FILE = Path(__file__).with_name("seed.yaml")
REACHES = ("projects", "department", "company", "group")          # narrowest first
POSITION_RANK = {"project": 0, "department": 1, "company": 2, "group": 3}
LETTERS = {"E": "export", "V": "view", "T": "tracked", "N": "none"}
# The app's PartRights (Role.parts); certify and sources are the Role's finance controls.
APP_PARTS = ("boards", "publish", "lens", "lensManage", "rooms", "evidence", "playbooks", "admin")
CONTROLS = ("certify", "sources")
# The "Preview as" personas the app knows, first in the list.
PERSONA_ORDER = ("cfo", "ceo", "hod", "emp")
COLORS = ("#6B4FC8", "#12A39A", "#2D5BA8", "#8A3B7A", "#2F6E4F", "#B4572F", "#7A5C2E", "#5C6370")


# -- seed ---------------------------------------------------------------------------------
@lru_cache
def seed() -> dict:
    return yaml.safe_load(SEED_FILE.read_text(encoding="utf-8"))


def levels_from_letters(letters: str) -> dict[str, str]:
    if len(letters) != len(DOMAINS) or any(c not in LETTERS for c in letters):
        raise ValueError(f"levels need one of E V T N per domain: {letters!r}")
    return {d: LETTERS[c] for d, c in zip(DOMAINS, letters, strict=True)}


def presets() -> list[dict]:
    return [{"id": p["id"], "name": p["name"], "reach": p["reach"],
             "levels": levels_from_letters(p["levels"]), "parts": sorted(p["parts"])}
            for p in seed()["presets"]]


def seed_mapping_rows() -> list[dict]:
    raw = seed()["mappings"]
    rows = [{"kind": "company", "brain_id": k, "business": v, "projects": None}
            for k, v in raw.get("companies", {}).items()]
    for kind, key in (("department", "departments"), ("project", "projects")):
        for brain_id, item in raw.get(key, {}).items():
            rows.append({"kind": kind, "brain_id": brain_id, "business": item["business"],
                         "projects": item.get("projects")})
    return rows


def ensure_seeded(conn) -> None:
    """Fill di.role_grants (presets) and, where configured, di.mappings when they are empty.
    Safe to run at once from several requests."""
    empty_roles = conn.execute(text("SELECT NOT EXISTS (SELECT 1 FROM di.role_grants)")).scalar()
    empty_maps = access_settings().seeds_mappings() and conn.execute(
        text("SELECT NOT EXISTS (SELECT 1 FROM di.mappings)")).scalar()
    if not (empty_roles or empty_maps):
        return
    with acting_as(system_actor("system:schedule")):
        if empty_roles:
            for p in presets():
                inserted = conn.execute(text(
                    """INSERT INTO di.role_grants(id,name,reach,levels,parts,preset,created_by)
                       VALUES(:id,:name,:reach,CAST(:levels AS jsonb),CAST(:parts AS jsonb),:id,
                              'system:schedule')
                       ON CONFLICT (id) DO NOTHING RETURNING id"""),
                    {**p, "levels": json.dumps(p["levels"]), "parts": json.dumps(p["parts"])}
                ).scalar()
                if inserted:
                    audit.record(conn, "role.seeded", "role", p["id"], after=p,
                                 reason="Preset seeded on first use")
        if empty_maps:
            for m in seed_mapping_rows():
                inserted = conn.execute(text(
                    """INSERT INTO di.mappings(kind,brain_id,business,projects,created_by)
                       VALUES(:kind,:brain_id,:business,CAST(:projects AS jsonb),'system:schedule')
                       ON CONFLICT DO NOTHING RETURNING id"""),
                    {**m, "projects": None if m["projects"] is None else json.dumps(m["projects"])}
                ).scalar()
                if inserted:
                    audit.record(conn, "mapping.seeded", "mapping", inserted, after=m,
                                 reason="Development seed (devbrain's organisation)")


# -- reading roles and mappings -----------------------------------------------------------
@dataclass(frozen=True)
class RoleGrant:
    id: str
    name: str
    reach: str
    levels: Mapping[str, str]
    parts: frozenset[str]
    preset: str | None
    version: int


def _role(row) -> RoleGrant:
    levels = {d: "none" for d in DOMAINS}
    levels.update({d: v for d, v in (row["levels"] or {}).items() if d in DOMAINS and v in LEVELS})
    return RoleGrant(id=row["id"], name=row["name"], reach=row["reach"], levels=levels,
                     parts=frozenset(p for p in (row["parts"] or []) if p in PARTS),
                     preset=row["preset"], version=row["version"])


def read_state(conn=None) -> tuple[dict[str, RoleGrant], list[dict]]:
    """Live roles by id and live mappings, seeding first when the tables are empty."""
    def run(c):
        ensure_seeded(c)
        roles = {r["id"]: _role(r) for r in c.execute(text(
            "SELECT * FROM di.role_grants WHERE deleted_at IS NULL ORDER BY id")).mappings()}
        maps = [dict(r) for r in c.execute(text(
            """SELECT id,kind,brain_id,business,projects,version,updated_at FROM di.mappings
               WHERE deleted_at IS NULL ORDER BY kind,brain_id,business""")).mappings()]
        return roles, maps

    if conn is not None:
        return run(conn)
    with engine().begin() as c:
        return run(c)


def grants_for(position: Position, mappings: Iterable[Mapping]) -> tuple[ScopeGrant, ...] | str:
    """What one position opens: '*' at the group, else the mapped grants (none if unmapped)."""
    if position.at == "group":
        return "*"
    found = []
    for m in mappings:
        if m["kind"] == position.at and m["brain_id"] == position.ref:
            projects = m["projects"]
            found.append(ScopeGrant(m["business"], None if projects is None else tuple(projects)))
    return tuple(found)


def within_reach(position: Position, role: RoleGrant) -> bool:
    return POSITION_RANK[position.at] <= REACHES.index(role.reach)


@dataclass(frozen=True)
class Effective:
    roles: tuple[str, ...]
    scope: object
    levels: dict
    parts: frozenset[str]
    reach: str
    opens: dict           # domain -> level -> the rows open at that level
    opened_by: dict       # part -> "role", "brain" or both, in that order


def effective_access(positions: Iterable[Position], perms: Iterable[str],
                     roles: Mapping[str, RoleGrant], mappings: list[dict]) -> Effective:
    """Scope, levels and parts from positions, roles and mappings (pure: no I/O). A role's levels
    apply only to the rows of the positions it is held at; `levels` is the highest anywhere."""
    perms = frozenset(perms)
    held, grants, everything = [], [], False
    levels = {d: "none" for d in DOMAINS}
    opens: dict[str, dict] = {d: {} for d in DOMAINS}
    role_parts: set[str] = set()
    reach = None
    for position in positions:
        role = roles.get(position.role)
        if role is None or not within_reach(position, role):
            continue
        opened = grants_for(position, mappings)
        if opened == "*":
            everything = True
        else:
            grants.extend(opened)
        if role.id not in held:
            held.append(role.id)
        for d in DOMAINS:
            level = role.levels[d]
            opens[d][level] = union(opens[d].get(level, ()), opened)
            if LEVELS.index(level) > LEVELS.index(levels[d]):
                levels[d] = level
        role_parts |= role.parts
        if reach is None or REACHES.index(role.reach) > REACHES.index(reach):
            reach = role.reach
    # A part is open when a held role grants it or a Brain permission opens it.
    brain_parts = {part for perm, part in PERMISSION_PARTS.items() if perm in perms}
    opened_by = {p: [*(["role"] if p in role_parts else []),
                     *(["brain"] if p in brain_parts else [])]
                 for p in PARTS if p in role_parts | brain_parts}
    scope = "*" if everything else normalise_grants(grants)
    return Effective(roles=tuple(held), scope=scope, levels=levels,
                     parts=frozenset(opened_by), reach=reach or "projects", opens=opens,
                     opened_by=opened_by)


# -- people the engine has seen -------------------------------------------------------------
_seen: dict[str, tuple[str, float]] = {}
SEEN_SECONDS = 300


def forget_seen() -> None:
    """Tests: the memo of who was recorded lately (the tables are emptied between tests)."""
    _seen.clear()


def remember(identity: Identity) -> None:
    """Record who signed in and the positions Brain gave (ids only), at most every few minutes
    per person unless something changed."""
    body = {"name": identity.name, "title": identity.title,
            "positions": [p.as_dict() for p in identity.positions],
            "perms": sorted(identity.perms)}
    digest = hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()
    last = _seen.get(identity.id)
    if last and last[0] == digest and time.monotonic() - last[1] < SEEN_SECONDS:
        return
    with engine().begin() as conn:
        conn.execute(text(
            """INSERT INTO di.access_people(id,name,title,positions,perms)
               VALUES(:id,:name,:title,CAST(:positions AS jsonb),CAST(:perms AS jsonb))
               ON CONFLICT (id) DO UPDATE SET
                   -- Brain's answer for a job carries positions and no name: keep the one we have.
                   name=COALESCE(NULLIF(EXCLUDED.name,''), di.access_people.name),
                   title=COALESCE(NULLIF(EXCLUDED.title,''), di.access_people.title),
                   positions=EXCLUDED.positions, perms=EXCLUDED.perms, last_seen=now()"""),
            {"id": identity.id, "name": identity.name, "title": identity.title,
             "positions": json.dumps(body["positions"]), "perms": json.dumps(body["perms"])})
    _seen[identity.id] = (digest, time.monotonic())


def stored_name(person_id: str) -> dict:
    """The name and title from the person's last sign-in, for a job: Brain's positions carry neither."""
    with engine().connect() as conn:
        row = conn.execute(text("SELECT name, title FROM di.access_people WHERE id=:id"),
                           {"id": person_id}).mappings().first()
    return dict(row) if row and row["name"] else {}


def named_by_brain(person_id: str) -> dict:
    """For somebody who has never opened the app. No name is no reason to stop: {} when Brain cannot say."""
    from app.brain import BrainError, BrainUnavailable, brain

    try:
        found = brain().people([person_id])
    except (BrainError, BrainUnavailable, LookupError, RuntimeError):
        return {}
    return {"name": found[0].name, "title": found[0].title} if found else {}


def known_people(conn=None) -> list[dict]:
    sql = "SELECT * FROM di.access_people ORDER BY name, id"
    if conn is not None:
        return [dict(r) for r in conn.execute(text(sql)).mappings()]
    with engine().connect() as c:
        return [dict(r) for r in c.execute(text(sql)).mappings()]


def positions_of(row: Mapping) -> tuple[Position, ...]:
    return tuple(Position.from_claim(p) for p in row.get("positions") or [])


def initials(name: str) -> str:
    words = [w for w in name.replace("-", " ").split() if w[:1].isalpha()]
    return "".join(w[0] for w in words[:2]).upper() or "?"


def present_person(row: Mapping) -> dict:
    pid = row["id"]
    color = COLORS[int(hashlib.sha256(pid.encode()).hexdigest(), 16) % len(COLORS)]
    name = row.get("name") or pid
    return {"id": pid, "name": name, "initials": initials(name), "title": row.get("title") or "",
            "color": color}


# -- the actor ----------------------------------------------------------------------------
def build(identity: Identity) -> Actor:
    """The kernel's actor builder: token (and job) people through roles and mappings."""
    if identity.source == "dev":
        return default_actor(identity)
    roles, mappings = read_state()
    found = effective_access(identity.positions, identity.perms, roles, mappings)
    if not identity.name:
        identity = replace(identity, **(stored_name(identity.id) or named_by_brain(identity.id)))
    if identity.source in ("token", "job"):
        remember(identity)
    return Actor(id=identity.id, name=identity.name, title=identity.title, kind="person",
                 positions=identity.positions, scope=found.scope, levels=found.levels,
                 opens=found.opens, parts=found.parts, perms=identity.perms)


def holders(role_id: str, people: list[dict]) -> list[dict]:
    return [p for p in people if any(pos.role == role_id for pos in positions_of(p))]


THEIRS = frozenset({"evidence"})     # parts that open what other people are working on


def actor_as_role(admin: Actor, role_id: str) -> Actor | None:
    """Preview as a role: the role's levels and parts, and the scope where one person who holds
    it (the first by id) holds it; a role nobody holds sees everything only if it is a group
    role, and nothing otherwise. Parts are the role's own (the preview shows the role, not a
    person's Brain permissions).

    A preview is a way of looking, never a way in: it shows no figure, row or task its viewer could not open as
    themselves. Each domain is at the lower of the two levels and on the rows both hold, and Evidence, which opens other
    people's tasks, is there only for who holds it. `me` says when something was left out."""
    roles, mappings = read_state()
    role = roles.get(role_id)
    if role is None:
        return None
    people = sorted(holders(role_id, known_people()), key=lambda p: p["id"])
    if people:
        positions = tuple(p for p in positions_of(people[0]) if p.role == role_id)
    elif role.reach == "group":
        positions = (Position(role_id, "group", None),)
    else:
        positions = ()
    found = effective_access(positions, (), {role_id: role}, mappings)
    return Actor(id=admin.id, name=admin.name, title=admin.title, kind="person",
                 positions=positions, scope=intersect(found.scope, admin.scope),
                 levels={d: min(level, admin.levels[d], key=LEVELS.index) for d, level in role.levels.items()},
                 opens={d: {level: intersect(rows, admin.scope_for(d, level)) for level, rows in by_level.items()}
                        for d, by_level in found.opens.items()},
                 parts=frozenset(role.parts) - (THEIRS - admin.parts), perms=admin.perms)


set_actor_builder(build)
set_preview_builder(actor_as_role)


# -- the tracked-figure exception -----------------------------------------------------------
TrackedSource = Callable[[Actor], Iterable[Mapping]]
_tracked_sources: dict[str, TrackedSource] = {}


def register_tracked(name: str, source: TrackedSource) -> None:
    """A module that links tasks to figures adds its source here: (actor) -> TrackedTaskRef
    mappings {id, kpi, slice, owner, raiser, watchers} for tasks the actor owns, raised or
    watches. Registering the same name again replaces it."""
    _tracked_sources[name] = source


def tracked(actor: Actor) -> list[dict]:
    """The figures a person's own tasks open to them. A role that is previewed is on no task: the preview shows what the
    role opens, not what its viewer's tasks do."""
    if actor.kind != "person" or actor.previewing:
        return []
    found, seen = [], set()
    for source in list(_tracked_sources.values()):
        for item in source(actor) or ():
            ref = {"id": str(item["id"]), "kpi": str(item["kpi"]),
                   "slice": str(item.get("slice") or "Group"), "owner": str(item.get("owner") or ""),
                   "raiser": str(item.get("raiser") or ""),
                   "watchers": [str(w) for w in item.get("watchers") or []]}
            if actor.id not in (ref["owner"], ref["raiser"], *ref["watchers"]):
                continue
            if ref["id"] not in seen:
                seen.add(ref["id"])
                found.append(ref)
    return found


def tracks(actor: Actor, kpi: str, slice_: str | None = None) -> bool:
    return any(t["kpi"] == kpi and (slice_ is None or t["slice"] == slice_) for t in tracked(actor))


# -- the app's shapes -----------------------------------------------------------------------
def app_parts(parts: Iterable[str]) -> dict[str, bool]:
    parts = set(parts)
    return {p: p in parts for p in APP_PARTS}


def present_role(role: RoleGrant, people: list[dict] | None = None) -> dict:
    return {"id": role.id, "name": role.name,
            "people": [p["id"] for p in holders(role.id, people or [])],
            "scope": role.reach, "levels": dict(role.levels), "parts": app_parts(role.parts),
            "certify": "certify" in role.parts, "sources": "sources" in role.parts,
            "preset": role.preset, "version": role.version}


def list_roles() -> list[dict]:
    roles, _ = read_state()
    people = known_people()
    return [present_role(r, people) for r in roles.values()]


def list_presets() -> list[dict]:
    return [{"id": p["id"], "name": p["name"], "scope": p["reach"], "levels": p["levels"],
             "parts": app_parts(p["parts"]), "certify": "certify" in p["parts"],
             "sources": "sources" in p["parts"]} for p in presets()]


def primary_role(actor: Actor, roles: Mapping[str, RoleGrant]) -> str | None:
    if actor.previewing:
        return actor.previewing
    for position in actor.positions:
        if position.role in roles:
            return position.role
    return None


def present_opens(opens: Mapping) -> dict:
    """{domain: "*" or the grants it is open on at View}; a closed domain is an empty list."""
    return {d: "*" if by_level["view"] == "*" else [g.as_dict() for g in by_level["view"]]
            for d, by_level in opens.items()}


def me(actor: Actor) -> dict:
    """MyAccess: the person, the role as the actor holds it (levels and parts already combined
    across roles, and cut by Brain permissions), and the tracked tasks."""
    roles, _ = read_state()
    role_id = primary_role(actor, roles)
    role = roles.get(role_id) if role_id else None
    if actor.previewing:
        name = role.name if role else role_id
    else:
        name = actor.title or (role.name if role else "No data role")
    reach = role.reach if role else "projects"
    if actor.scope == "*":
        reach = "group"
    person = present_person({"id": actor.asked_by, "name": actor.name, "title": actor.title})
    own = role_id
    if actor.previewing:
        row = next((p for p in known_people() if p["id"] == actor.asked_by), None)
        own = next((p.role for p in positions_of(row or {}) if p.role in roles), None)
    return {
        "persona": role_id or "emp",
        "person": person,
        "role": {"id": role_id or "none", "name": name, "people": [actor.asked_by], "scope": reach,
                 "levels": dict(actor.levels), "parts": app_parts(actor.parts),
                 "certify": "certify" in actor.parts, "sources": "sources" in actor.parts},
        "tracked": tracked(actor),
        # Additive: where the actor's rows come from ('*' or business/project grants).
        "scope": "*" if actor.scope == "*" else [g.as_dict() for g in actor.scope],
        # Where each domain is open at View: a level applies only where its role is held.
        "opens": present_opens(actor.opens),
        "previewing": actor.previewing,
        # The preview leaves out what its viewer may not open themselves.
        "previewCut": bool(actor.previewing and role and (
            any(actor.levels[d] != level for d, level in role.levels.items()) or set(role.parts) - actor.parts)),
        # The person's own role while previewing another: choosing it ends the preview.
        "ownRole": own,
    }


def personas() -> list[dict]:
    """The "Preview as" choices: every live role, the app's four personas first, each drawn as
    the first person known to hold it (or the role itself when nobody does yet)."""
    roles, _ = read_state()
    people = known_people()
    order = sorted(roles, key=lambda r: (PERSONA_ORDER.index(r) if r in PERSONA_ORDER
                                         else len(PERSONA_ORDER), r))
    out = []
    for role_id in order:
        role = roles[role_id]
        holder = sorted(holders(role_id, people), key=lambda p: p["id"])
        p = present_person(holder[0]) if holder else None
        out.append({"id": role_id, "person": p["id"] if p else "",
                    "name": p["name"] if p else role.name, "title": role.name, "role": role_id,
                    "initials": p["initials"] if p else initials(role.name)})
    return out


def people() -> list[dict]:
    return [present_person(p) for p in known_people()]


def effective(person_id: str) -> dict:
    """A person's effective access, from the positions Brain gives now (or, when Brain cannot
    be asked, the positions they last signed in with)."""
    roles, mappings = read_state()
    row = next((p for p in known_people() if p["id"] == person_id), None)
    positions, perms = None, None
    from app.brain import BrainError, BrainUnavailable, brain

    try:
        found = brain().positions(person_id)
    except (BrainError, BrainUnavailable):  # Brain down or not configured: what they last signed in with
        if row is not None:
            positions, perms = positions_of(row), frozenset(row.get("perms") or [])
    else:
        if found is not None:
            active = getattr(found, "active", True)
            positions = tuple(Position(role=str(p.role), at=str(p.at),
                                       ref=None if p.ref is None else str(p.ref))
                              for p in found.positions) if active else ()
            perms = frozenset(found.perms) if active else frozenset()
    if positions is None:
        raise DataError("not_found", "Nobody by that id is known.")
    if row is None:
        try:
            found_people = brain().people([person_id])
        except (BrainError, BrainUnavailable):
            found_people = []
        row = {"id": person_id, "name": found_people[0].name if found_people else person_id,
               "title": found_people[0].title if found_people else ""}
    person = present_person(row)
    found_access = effective_access(positions, perms or (), roles, mappings)
    return {"person": person, "roles": list(found_access.roles), "scope": found_access.reach
            if found_access.scope != "*" else "group",
            "levels": found_access.levels, "parts": app_parts(found_access.parts),
            # Additive: the rows and the finance controls.
            "grants": "*" if found_access.scope == "*" else [g.as_dict() for g in found_access.scope],
            "certify": "certify" in found_access.parts, "sources": "sources" in found_access.parts,
            # Where each domain is open at View, and what opened each part: the role, a Brain
            # permission, or both.
            "opens": present_opens(Actor(id=person_id, name="", title="", kind="person",
                                         scope=found_access.scope, levels=found_access.levels,
                                         opens=found_access.opens).opens),
            "openedBy": found_access.opened_by,
            # The parts a Brain permission opens: a role's switch does not take these away.
            "fromBrain": sorted({PERMISSION_PARTS[p] for p in perms or ()
                                 if p in PERMISSION_PARTS})}


def who_can_see(domain: str) -> dict:
    if domain not in DOMAINS:
        raise DataError("not_found", "No such domain.")
    roles, _ = read_state()
    people = known_people()
    return {"domain": domain,
            "entries": [{"role": r.id, "level": r.levels[domain],
                         "people": [p["id"] for p in holders(r.id, people)]}
                        for r in roles.values() if r.levels[domain] != "none"]}


def list_mappings() -> list[dict]:
    _, maps = read_state()
    return [present_mapping(m) for m in maps]


def present_mapping(m: Mapping) -> dict:
    return {"id": str(m["id"]), "kind": m["kind"], "brainId": m["brain_id"],
            "business": m["business"], "projects": m["projects"], "version": m["version"]}


# -- writes -----------------------------------------------------------------------------------
def _reason(reason: str | None) -> str:
    reason = (reason or "").strip()
    if not reason:
        raise DataError("needs_reason", "Say why the access changes.")
    return reason


def update_grants(conn, actor: Actor, role_id: str, change: Mapping, reason: str | None,
                  version: int | None = None) -> dict:
    """Change a role's levels, parts and finance controls, with a reason, audited. A stale
    `version` (If-Match, when the caller sends one) is refused with the current role."""
    reason = _reason(reason)
    # Two changes to one role run one after the other: neither undoes the other unseen.
    conn.execute(text("SELECT 1 FROM di.role_grants WHERE id=:id FOR UPDATE"), {"id": role_id})
    roles, _ = read_state(conn)
    role = roles.get(role_id)
    if role is None:
        raise DataError("not_found", "No such role.")
    if version is not None and version != role.version:
        raise DataError("version_conflict", current=present_role(role, known_people(conn)))
    levels = dict(change.get("levels") or {})
    parts_change = dict(change.get("parts") or {})
    controls = dict(change.get("controls") or {})
    if any(d not in DOMAINS or v not in LEVELS for d, v in levels.items()):
        raise DataError("invalid", "Unknown domain or level.")
    if any(p not in APP_PARTS or not isinstance(v, bool) for p, v in parts_change.items()) or any(
            c not in CONTROLS or not isinstance(v, bool) for c, v in controls.items()):
        raise DataError("invalid", "Unknown part.")
    if not (levels or parts_change or controls):
        raise DataError("invalid", "Nothing to change.")
    own_roles = {p.role for p in actor.positions}
    if role_id in own_roles and parts_change.get("admin") is False:
        others = [r for r in own_roles if r != role_id and r in roles and "admin" in roles[r].parts]
        if not others:
            raise DataError("forbidden", "You cannot take the Data admin page away from your own role.")
    new_levels = {**role.levels, **levels}
    new_parts = set(role.parts)
    for p, on in {**parts_change, **controls}.items():
        (new_parts.add if on else new_parts.discard)(p)
    before = present_role(role)
    row = conn.execute(text(
        """UPDATE di.role_grants SET levels=CAST(:levels AS jsonb), parts=CAST(:parts AS jsonb),
               version=version+1, updated_at=now()
           WHERE id=:id AND deleted_at IS NULL RETURNING *"""),
        {"id": role_id, "levels": json.dumps(new_levels), "parts": json.dumps(sorted(new_parts))}
    ).mappings().one()
    after = present_role(_role(row), known_people(conn))
    audit.record(conn, "access.changed", "role", role_id,
                 before={k: before[k] for k in ("levels", "parts", "certify", "sources")},
                 after={k: after[k] for k in ("levels", "parts", "certify", "sources")},
                 reason=reason)
    return after


def create_role(conn, actor: Actor, body: Mapping) -> dict:
    """Add a role from a preset, under a new Brain role id."""
    reason = _reason(body.get("reason"))
    preset = next((p for p in presets() if p["id"] == body.get("preset")), None)
    if preset is None:
        raise DataError("invalid", "Choose a preset.")
    role_id, name = str(body.get("id") or "").strip(), str(body.get("name") or "").strip()
    if not name or len(name) > 80:
        raise DataError("invalid", "A role needs a name.")
    if not re.fullmatch(r"[a-z][a-z0-9_]{1,39}", role_id):
        raise DataError("invalid", "A role id is its Brain role id: lower-case letters, digits and _.")
    reach = body.get("scope") or preset["reach"]
    if reach not in REACHES:
        raise DataError("invalid", "Unknown reach.")
    from app.platform.outbox import guard_words

    guard_words(name, field="name")
    read_state(conn)
    inserted = conn.execute(text(
        """INSERT INTO di.role_grants(id,name,reach,levels,parts,preset,created_by)
           VALUES(:id,:name,:reach,CAST(:levels AS jsonb),CAST(:parts AS jsonb),:preset,:by)
           ON CONFLICT (id) DO NOTHING RETURNING *"""),
        {"id": role_id, "name": name, "reach": reach,
         "levels": json.dumps(preset["levels"]), "parts": json.dumps(preset["parts"]),
         "preset": preset["id"], "by": actor.id}).mappings().first()
    if inserted is None:
        raise DataError("invalid", "A role with that id exists.")
    role = present_role(_role(inserted), known_people(conn))
    audit.record(conn, "role.created", "role", role_id, after=role, reason=reason)
    return role


def set_mapping(conn, actor: Actor, kind: str, brain_id: str, body: Mapping) -> list[dict]:
    """Map one Brain company, department or project to data businesses (and project codes).
    The new list replaces the old one; an empty list unmaps it. Audited with a reason."""
    reason = _reason(body.get("reason"))
    if kind not in ("company", "department", "project"):
        raise DataError("not_found", "No such kind of mapping.")
    items = body.get("items")
    if not isinstance(items, list):
        raise DataError("invalid", "Give the businesses as a list.")
    clean = []
    for item in items:
        business = str((item or {}).get("business") or "").strip()
        projects = (item or {}).get("projects")
        if not business or (projects is not None and (
                not isinstance(projects, list) or not all(isinstance(p, str) and p for p in projects))):
            raise DataError("invalid", "Each mapping names a business and, optionally, project codes.")
        if kind == "project" and not projects:
            raise DataError("invalid", "A project maps to project codes.")
        clean.append({"business": business, "projects": projects})
    read_state(conn)
    before = [present_mapping(m) for m in conn.execute(text(
        """SELECT * FROM di.mappings WHERE kind=:k AND brain_id=:b AND deleted_at IS NULL"""),
        {"k": kind, "b": brain_id}).mappings()]
    conn.execute(text(
        """UPDATE di.mappings SET deleted_at=now(), deleted_by=:by, version=version+1
           WHERE kind=:k AND brain_id=:b AND deleted_at IS NULL"""),
        {"k": kind, "b": brain_id, "by": actor.id})
    for item in clean:
        conn.execute(text(
            """INSERT INTO di.mappings(kind,brain_id,business,projects,created_by)
               VALUES(:k,:b,:business,CAST(:projects AS jsonb),:by)"""),
            {"k": kind, "b": brain_id, "business": item["business"], "by": actor.id,
             "projects": None if item["projects"] is None else json.dumps(item["projects"])})
    after = [present_mapping(m) for m in conn.execute(text(
        """SELECT * FROM di.mappings WHERE kind=:k AND brain_id=:b AND deleted_at IS NULL
           ORDER BY business"""), {"k": kind, "b": brain_id}).mappings()]
    audit.record(conn, "mapping.changed", "mapping", f"{kind}:{brain_id}",
                 before=[{k: m[k] for k in ("business", "projects")} for m in before],
                 after=[{k: m[k] for k in ("business", "projects")} for m in after],
                 reason=reason)
    return after
