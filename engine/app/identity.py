"""Who is asking. Local personas stand in for sign-on; access is enforced in the views.

This is not authentication. It gives tasks an owner, rooms their members and the access
rule something to act on. Sign-on replaces the persona choice and feeds the same scope.
"""

import time
from contextvars import ContextVar

from app.db import all_rows
from app.errors import ServiceError

DEFAULT_PERSONA = "cfo"
_current = ContextVar("syncra_persona", default=DEFAULT_PERSONA)
_cache = {"at": 0.0, "rows": {}}


def personas():
    if time.monotonic() - _cache["at"] > 15 or not _cache["rows"]:
        rows = all_rows("SELECT id,name,title,department,businesses,projects FROM app.personas ORDER BY sort_order")
        _cache.update(at=time.monotonic(), rows={r["id"]: dict(r) for r in rows})
    return _cache["rows"]


def clear_cache():
    _cache.update(at=0.0, rows={})


def set_user(persona_id):
    known = personas()
    if persona_id and persona_id not in known:
        raise ServiceError("unknown_persona", "Unknown person.", 400)
    return _current.set(persona_id or DEFAULT_PERSONA)


def current_user():
    return _current.get()


def person(persona_id=None):
    row = personas().get(persona_id or current_user())
    if not row:
        return {"id": persona_id or current_user(), "name": "Local user", "title": "",
                "department": "", "businesses": None, "projects": None}
    return row


def access(persona_id=None):
    """Scope settings for the views. '*' means everything; a list is '|'-joined."""
    row = person(persona_id)
    return {
        "allowed_businesses": "*" if row["businesses"] is None else "|".join(row["businesses"]),
        "allowed_projects": "*" if row["projects"] is None else "|".join(row["projects"]),
    }
