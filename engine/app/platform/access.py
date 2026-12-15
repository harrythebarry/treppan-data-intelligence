"""What a route needs, declared once per route and checked before its handler runs.

    from app.platform.access import needs, part, level, signed_in

    @router.post("/boards/{id}:publish")
    def publish(id: str, actor: Actor = Depends(needs(part("publish")))):
        ...

Requirements: `public()` (no sign-in, no data: health only), `internal()` (Brain's service
token), `signed_in()` (any signed-in person; scope still cuts every figure), `part(*names)`
(any of the parts), `level(domain, minimum)` (a level on a domain), `owner(what)` (signed in;
the handler checks ownership of `what` and answers `not_owner`). A route with no declaration is
refused at request time and fails `tests/platform/test_route_list.py`.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.platform.actor import DOMAINS, LEVELS, PARTS, Actor, current_actor
from app.platform.errors import DataError

KINDS = ("public", "internal", "signed_in", "part", "level", "owner")


@dataclass(frozen=True)
class Requirement:
    kind: str
    parts: tuple[str, ...] = ()
    domain: str | None = None
    minimum: str | None = None
    what: str | None = None

    def __post_init__(self):
        if self.kind not in KINDS:
            raise ValueError(f"unknown requirement {self.kind!r}")
        for name in self.parts:
            if name not in PARTS:
                raise ValueError(f"unknown part {name!r}")
        if self.kind == "part" and not self.parts:
            raise ValueError("part() names at least one part")
        if self.kind == "level" and (self.domain not in DOMAINS or self.minimum not in LEVELS):
            raise ValueError("level() needs a known domain and level")

    def describe(self) -> str:
        if self.kind == "part":
            return "part:" + "|".join(self.parts)
        if self.kind == "level":
            return f"level:{self.domain}>={self.minimum}"
        if self.kind == "owner":
            return f"owner:{self.what}"
        return self.kind

    @property
    def needs_person(self) -> bool:
        return self.kind not in ("public", "internal")


def public() -> Requirement:
    return Requirement("public")


def internal() -> Requirement:
    return Requirement("internal")


def signed_in() -> Requirement:
    return Requirement("signed_in")


def part(*names: str) -> Requirement:
    return Requirement("part", parts=tuple(names))


def level(domain: str, minimum: str = "view") -> Requirement:
    return Requirement("level", domain=domain, minimum=minimum)


def owner(what: str) -> Requirement:
    return Requirement("owner", what=what)


def check(actor: Actor | None, requirement: Requirement) -> Actor | None:
    """Raise unless the actor meets the requirement. Returns the actor."""
    if requirement.kind == "public":
        return actor
    if actor is None:
        raise DataError("unauthenticated", "Sign in to continue.")
    if requirement.kind == "internal":
        if actor.kind != "service":
            raise DataError("forbidden", "This route is for Brain's service only.")
        return actor
    if actor.kind != "person":
        raise DataError("forbidden", "Only a person may use this route.")
    if requirement.kind == "part" and not any(actor.has(p) for p in requirement.parts):
        raise DataError("forbidden", "Your role does not include this.")
    if requirement.kind == "level" and not actor.at_least(requirement.domain,
                                                         requirement.minimum):
        raise DataError("forbidden", "Your role does not open these figures.")
    return actor


def needs(requirement: Requirement):
    """A FastAPI dependency that checks the requirement and gives the handler the actor."""

    def dependency() -> Actor | None:
        from app.platform.actor import optional_actor

        actor = optional_actor() if requirement.kind == "public" else current_actor()
        return check(actor, requirement)

    dependency.__access__ = requirement  # type: ignore[attr-defined]
    dependency.__name__ = f"needs_{requirement.describe().replace(':', '_')}"
    return dependency


def ensure_owner(actor: Actor, owner_id: str | None, detail: str = "Only the owner may do this."):
    """For `owner(...)` routes: answer `not_owner` unless the actor owns the object."""
    if owner_id is None or actor.id != owner_id:
        raise DataError("not_owner", detail)
