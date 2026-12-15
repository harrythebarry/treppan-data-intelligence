"""Who is asking: a thin reader of the current actor (app/platform/actor.py).

Kept so the engine's existing call sites work unchanged. There is no default person: with no
actor, `current_user()` and `access()` raise `unauthenticated`. The seeded personas remain the
people of dev sign-in (AUTH_MODE=dev) and are listed by `personas()`.
"""

import time

from app.db import all_rows
from app.platform.actor import current_actor, legacy_view, reset_actor, set_actor

_cache = {"at": 0.0, "rows": {}}


def personas():
    """The seeded personas (dev sign-in), by id."""
    if time.monotonic() - _cache["at"] > 15 or not _cache["rows"]:
        rows = all_rows("SELECT id,name,title,department,businesses,projects FROM app.personas "
                        "ORDER BY sort_order")
        _cache.update(at=time.monotonic(), rows={r["id"]: dict(r) for r in rows})
    return _cache["rows"]


def clear_cache():
    _cache.update(at=0.0, rows={})


def set_user(persona_id):
    """Act as a person from here on in this context (tests and scripts). An unknown person is
    refused in dev mode; the actor is re-derived as `actor_for_person` does."""
    from app.config import settings
    from app.platform.auth import UnknownPersona

    if settings().auth_mode == "dev" and persona_id not in personas():
        raise UnknownPersona()
    return _current.set(persona_id)


def current_user():
    """The current actor's id."""
    return current_actor().id


def person(persona_id=None):
    """The current actor (or a named persona) in the shape the engine API has always shown."""
    if persona_id is not None and persona_id != _current_id():
        row = personas().get(persona_id)
        if row:
            return row
        return {"id": persona_id, "name": "Unknown person", "title": "", "department": "",
                "businesses": [], "projects": []}
    actor = current_actor()
    row = personas().get(actor.asked_by) if actor.kind == "person" else None
    if actor.scope == "*":
        businesses = projects = None
    else:
        businesses = [g.business for g in actor.scope]
        restricted = [g for g in actor.scope if g.projects is not None]
        projects = sorted({p for g in restricted for p in g.projects}) if restricted else None
    return {"id": actor.asked_by, "name": actor.name, "title": actor.title,
            "department": (row or {}).get("department", ""), "businesses": businesses,
            "projects": projects}


def access(persona_id=None):
    """Scope settings for the views: the grants, and the earlier flat lists for old readers."""
    actor = current_actor()
    if persona_id is not None and persona_id != actor.id:
        from app.platform.people import actor_for_person

        actor = actor_for_person(persona_id)
    return legacy_view(actor.scope)


def _current_id():
    from app.platform.actor import optional_actor

    actor = optional_actor()
    return actor.id if actor else None


class _PersonSetter:
    """`_current.set(person_id)` as the worker and connectors call it: runs as that person,
    with access re-derived now (app.platform.people.actor_for_person)."""

    def set(self, person_id):
        from app.platform.people import actor_for_person

        return set_actor(actor_for_person(person_id))

    def reset(self, token):
        reset_actor(token)

    def get(self):
        return _current_id()


_current = _PersonSetter()
