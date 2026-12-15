"""The append-only audit and the request log.

`record(conn, action, object_type, object_id, before=, after=, reason=)` writes one event in the
caller's transaction: who (the current actor, and the role they preview), what, before and
after, why, the scope they acted in, the load and the request. `di.audit` refuses updates and
deletes at the database. People read it who may open no figure, so what is passed as before and
after names things and holds no figure, and the figures in a reason are taken out here: whoever
needs them reads the reason where it was given. The request log is one JSON line per request (app.main).
"""

from __future__ import annotations

import json
import re
from contextvars import ContextVar
from typing import Any

from fastapi.encoders import jsonable_encoder
from sqlalchemy import text

from app.platform.actor import Actor, current_actor

# Reasons kept word for word: why access or the plumbing changed, written by who runs them.
KEEPS_REASON = frozenset({"role", "mapping", "source", "connection"})

# An amount somebody typed into a name or a filter: with its currency, unit or separators, or five digits and more on
# their own. Ids, dates, codes and versions are not.
AMOUNT = re.compile(r"""AED\s*\d[\d.,]*(\s*(million|billion|[kmb]|bn|mn)\b)?
                      | (?<![\w-])\d[\d.,]*\s*(%|(million|billion|[kmb]|bn|mn)\b)
                      | (?<![\w-])\d{1,3}(,\d{3})+(\.\d+)?
                      | (?<![\w.-])\d{5,}(\.\d+)?(?![\w-])""", re.IGNORECASE | re.VERBOSE)

current_request_id: ContextVar[str | None] = ContextVar("data_request_id", default=None)


def _json(value: Any) -> str | None:
    if value is None:
        return None
    return json.dumps(_without_amounts(jsonable_encoder(value)), default=str)


def _without_amounts(value: Any) -> Any:
    if isinstance(value, str):
        return re.sub(r"\s+", " ", AMOUNT.sub("", value)).strip() if AMOUNT.search(value) else value
    if isinstance(value, dict):
        return {k: _without_amounts(v) for k, v in value.items()}
    return [_without_amounts(v) for v in value] if isinstance(value, list) else value


def record(conn, action: str, object_type: str, object_id, before: Any = None,
           after: Any = None, reason: str | None = None, actor: Actor | None = None,
           load: str | None = None) -> int:
    """Append one audit event in the caller's transaction. Returns its id."""
    from app.db import current_load
    from app.platform.outbox import without_figures

    if reason and object_type not in KEEPS_REASON:
        reason = without_figures(reason) or None
    actor = actor or current_actor()
    if not action or not object_type or object_id in (None, ""):
        raise ValueError("an audit event names an action and an object")
    return conn.execute(text(
        """INSERT INTO di.audit(actor,actor_kind,previewing,action,object_type,object_id,before,
                                after,reason,scope,scope_hash,load,request_id)
           VALUES(:actor,:kind,:preview,:action,:otype,:oid,CAST(:before AS jsonb),
                  CAST(:after AS jsonb),:reason,:scope,:hash,:load,:rid) RETURNING id"""),
        {"actor": actor.asked_by, "kind": actor.kind, "preview": actor.previewing, "action": action,
         "otype": object_type, "oid": str(object_id), "before": _json(before),
         "after": _json(after), "reason": reason, "scope": actor.grants_setting,
         "hash": actor.scope_hash, "load": load or current_load.get(),
         "rid": current_request_id.get()}).scalar_one()


def events(conn, object_type: str | None = None, object_id=None, actor: str | None = None,
           limit: int = 100) -> list[dict]:
    """Audit events, newest first, for Admin and tests."""
    clauses, params = [], {"limit": limit}
    if object_type:
        clauses.append("object_type=:otype")
        params["otype"] = object_type
    if object_id is not None:
        clauses.append("object_id=:oid")
        params["oid"] = str(object_id)
    if actor:
        clauses.append("actor=:actor")
        params["actor"] = actor
    where = " WHERE " + " AND ".join(clauses) if clauses else ""
    return [dict(r) for r in conn.execute(text(
        f"SELECT * FROM di.audit{where} ORDER BY id DESC LIMIT :limit"), params).mappings()]


def request_line(method: str, route: str, status: int, duration_ms: int,
                 request_id: str | None, actor: Actor | None, load: str | None) -> dict:
    """The request log entry: actor, route (its template, never the values), scope hash, load."""
    return {"event": "request", "request_id": request_id, "method": method, "route": route,
            "status": status, "duration_ms": duration_ms,
            "actor": actor.asked_by if actor else None,
            "actor_kind": actor.kind if actor else None,
            "previewing": actor.previewing if actor else None,
            "scope_hash": actor.scope_hash if actor else None, "load": load}
