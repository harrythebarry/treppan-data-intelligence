"""Data admin: recently deleted and restore, the audit, KPI definitions and sign-off, loads and
their controls, source changes, the refresh schedule and mapping suggestions.

Each module registers what it can delete with `app.platform.lifecycle.register`; the list here
reads that registry, so a new module's types appear without being named.
"""

from __future__ import annotations

import re
import unicodedata
from datetime import timedelta

from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app import db
from app.connectors import CONNECTORS, next_run
from app.domain import model_for
from app.modules.figures.domains import domain_of
from app.platform import audit, lifecycle
from app.platform.actor import Actor
from app.platform.errors import DataError
from app.semantic_model import clear_review_cache, measure_states


def reason_of(reason: str | None) -> str:
    reason = (reason or "").strip()
    if not reason:
        raise DataError("needs_reason", "Say why.")
    return reason


# -- recently deleted ------------------------------------------------------------------------
def deleted(conn, actor: Actor) -> list[dict]:
    """Everything deleted in the last 30 days, across every registered type: all of it for the
    data administrator, otherwise what the person deleted themselves. Records are never listed, and
    a private row only to the person who deleted it."""
    out = []
    for entry in list(lifecycle.REGISTRY.values()):
        name = entry.name_column if entry.name_column and re.fullmatch(r"\w+", entry.name_column) else None
        shown = f"{name}::text" if name else "NULL"
        keep = f" AND NOT ({entry.is_record})" if entry.is_record else ""
        own = " AND deleted_by=:me"
        if actor.has("admin"):      # a private row is there for the person who deleted it and nobody else
            own = f" AND (deleted_by=:me OR NOT COALESCE(({entry.is_private}), true))" if entry.is_private else ""
        try:
            with conn.begin_nested():
                rows = conn.execute(text(
                    f"""SELECT id, {shown} AS name, deleted_at, deleted_by FROM {entry.table}
                        WHERE deleted_at IS NOT NULL
                          AND deleted_at > now() - make_interval(days => :days){keep}{own}"""),
                    {"days": lifecycle.RESTORE_DAYS, "me": actor.id}).mappings().all()
        except SQLAlchemyError:
            continue   # a type whose table is not there yet lists nothing
        for r in rows:
            out.append({"type": entry.type, "id": str(r["id"]),
                        "name": r["name"] or entry.type.replace("_", " "),
                        "deletedBy": r["deleted_by"], "deletedAt": r["deleted_at"],
                        "restoreUntil": r["deleted_at"] + timedelta(days=lifecycle.RESTORE_DAYS)})
    out.sort(key=lambda d: (d["deletedAt"], d["type"], d["id"]), reverse=True)
    return out


def restore(conn, actor: Actor, type_: str, object_id: str) -> dict:
    if type_ not in lifecycle.REGISTRY:
        raise DataError("not_found")
    row = lifecycle.fetch(conn, type_, object_id, include_deleted=True)
    if row is None or row["deleted_at"] is None:
        raise DataError("not_found")
    if row["deleted_by"] != actor.id and lifecycle.is_private(conn, type_, object_id):
        raise DataError("not_found")
    if not actor.has("admin") and row["deleted_by"] != actor.id:
        raise DataError("forbidden", "Only the person who deleted it, or the data administrator, restores it.")
    lifecycle.restore(conn, type_, object_id)
    return {"type": type_, "id": str(object_id)}


# -- the audit -------------------------------------------------------------------------------
def scope_words(setting: str | None) -> str:
    if not setting or setting == "*":
        return "group"
    try:
        import json

        grants = json.loads(setting)
        return ", ".join(g["business"] for g in grants) or "none"
    except (ValueError, TypeError, KeyError):
        return "restricted"


def present_event(r) -> dict:
    out = {"id": str(r["id"]), "at": r["at"], "actor": r["actor"], "action": r["action"],
           "object": {"type": r["object_type"], "id": r["object_id"]},
           "scope": scope_words(r["scope"])}
    for key in ("before", "after", "reason"):
        if r[key] is not None:
            out[key] = r[key]
    if r["load"]:
        out["load"] = r["load"]
    if r["previewing"]:
        out["previewing"] = r["previewing"]
    return out


def audit_page(conn, filters: dict, limit: int, after: int | None) -> dict:
    where, params = [], {"limit": limit + 1}
    if filters.get("actor"):
        where.append("actor=:actor")
        params["actor"] = filters["actor"]
    if filters.get("type"):
        where.append("object_type=:otype")
        params["otype"] = filters["type"]
    if filters.get("object"):
        where.append("object_id=:oid")
        params["oid"] = filters["object"]
    if filters.get("q"):
        like = "%" + re.sub(r"([\\%_])", r"\\\1", filters["q"].strip()) + "%"
        where.append("""(action ILIKE :q OR replace(action,'.',' ') ILIKE :q OR object_type ILIKE :q
                         OR replace(object_type,'_',' ') ILIKE :q OR object_id ILIKE :q
                         OR actor ILIKE :q OR coalesce(reason,'') ILIKE :q
                         OR coalesce(before::text,'') ILIKE :q OR coalesce(after::text,'') ILIKE :q)""")
        params["q"] = like
    if after is not None:
        where.append("id < :after")
        params["after"] = after
    clause = " WHERE " + " AND ".join(where) if where else ""
    rows = conn.execute(text(
        f"""SELECT id, at, actor, previewing, action, object_type, object_id, before, after, reason,
                   scope, load FROM di.audit{clause} ORDER BY id DESC LIMIT :limit"""),
        params).mappings().all()
    more = len(rows) > limit
    rows = rows[:limit]
    return {"items": [present_event(r) for r in rows], "rows": rows, "more": more}


# -- KPIs and their sign-off -----------------------------------------------------------------
def signoffs(conn) -> dict[str, dict]:
    return {r["kpi"]: dict(r) for r in conn.execute(text(
        "SELECT kpi, signed_by, signed_at, load_id, reason FROM di.admin_kpi_signoffs "
        "WHERE withdrawn_at IS NULL")).mappings()}


def kpi_state(engine_state: dict, signed: dict | None) -> tuple[str, str]:
    """The engine's own state (`semantic_model.measure_states` reads the sign-offs): a KPI that
    does not reconcile is under review whoever signed it, and one whose definition has changed
    since needs signing again."""
    state = engine_state["state"]
    if signed and state == "certified":
        return "certified", "Certified, signed off by finance"
    if signed and state != "under_review":
        return state, "Its definition changed since it was signed off"
    return state, engine_state["label"]


def present_kpi(measure: dict, engine_state: dict, signed: dict | None) -> dict:
    state, label = kpi_state(engine_state, signed)
    out = {"id": measure["id"], "label": measure["label"], "domain": domain_of(measure["id"]),
           "owner": measure["owner"], "kind": measure["kind"], "definition": measure["definition"],
           "signoffState": state, "signoff": label, "reasons": list(engine_state["reasons"]),
           "canCertify": state in ("reconciled", "draft")}
    if signed:
        out.update(signedOffBy=signed["signed_by"], signedOffAt=signed["signed_at"],
                   signedOffReason=signed["reason"])
    return out


def kpis(conn, actor: Actor) -> list[dict]:
    """Every KPI and its sign-off. `canCertify` is for who may sign off: a data administrator reads the list."""
    pub = db.publication()
    if not pub:
        raise DataError("data_unavailable", "No load is published.")
    model, states, signed = model_for(pub["semantic_version"]), measure_states(pub), signoffs(conn)
    out = [present_kpi({**m, "id": mid}, states[mid], signed.get(mid)) for mid, m in model.measures.items()]
    return out if actor.has("certify") else [k | {"canCertify": False} for k in out]


def certify(conn, actor: Actor, kpi_id: str, reason: str | None) -> dict:
    reason = reason_of(reason)
    pub = db.publication()
    if not pub:
        raise DataError("data_unavailable", "No load is published.")
    model = model_for(pub["semantic_version"])
    if kpi_id not in model.measures:
        raise DataError("not_found", "That KPI is not in the catalogue.")
    state = measure_states(pub)[kpi_id]
    if state["state"] == "under_review":
        raise DataError("invalid", "This KPI does not reconcile on the current load, so it is "
                                   "under review and cannot be signed off.")
    conn.execute(text("SELECT pg_advisory_xact_lock(hashtext(:k))"), {"k": f"signoff:{kpi_id}"})
    signed = signoffs(conn).get(kpi_id)
    if signed and state["state"] == "certified":
        raise DataError("has_decision", "This KPI is already signed off.")
    if signed:          # of an earlier definition: it stays as a record, and this one replaces it
        conn.execute(text("UPDATE di.admin_kpi_signoffs SET withdrawn_at=now(), withdrawn_by=:by "
                          "WHERE kpi=:k AND withdrawn_at IS NULL"), {"k": kpi_id, "by": actor.id})
    conn.execute(text(
        """INSERT INTO di.admin_kpi_signoffs(kpi, load_id, reason, signed_by)
           VALUES(:k, :l, :r, :by)"""), {"k": kpi_id, "l": str(pub["id"]), "r": reason, "by": actor.id})
    audit.record(conn, "kpi.certified", "kpi", kpi_id, before={"signoff": state["label"]},
                 after={"signoff": "certified"}, reason=reason)
    done = signoffs(conn)[kpi_id]       # this transaction's own, which the engine cannot read yet
    return present_kpi({**model.measures[kpi_id], "id": kpi_id}, {**state, "state": "certified"}, done)


# -- loads, controls, source changes ---------------------------------------------------------
def loads() -> list[dict]:
    active = db.publication()
    out = []
    for pub in reversed(db.publications()):
        q = pub["quality"] or {}
        out.append({"id": str(pub["id"]), "asOf": str(pub["as_of"]), "label": pub["label"],
                    "loadedAt": pub["loaded_at"], "active": bool(active and pub["id"] == active["id"]),
                    "sample": bool(q.get("sample")), "rows": q.get("rows", {}),
                    "controlsPassed": q.get("controls_passed"), "controlsTotal": q.get("controls_total"),
                    "watchItems": q.get("watch_items")})
    return out


def load_controls(load_id: str) -> list[dict]:
    pub = db.publication(load_id)
    if not pub:
        raise DataError("not_found", "No such load.")
    rows = db.all_rows(
        """SELECT control_id,label,source_report,status FROM ops.control_results
           WHERE batch_id=:b ORDER BY status DESC, control_id""", {"b": pub["batch_id"]})
    return [{"id": r["control_id"], "label": r["label"], "source": r["source_report"],
             "status": r["status"]} for r in rows]   # the amounts are figures: not listed here


def activate(conn, actor: Actor, load_id: str, reason: str | None) -> dict:
    reason = reason_of(reason)
    try:
        pub = db.publication(load_id)
    except Exception as error:
        raise DataError("not_found", "No such load.") from error
    if not pub:
        raise DataError("not_found", "No such load.")
    before = conn.execute(text("SELECT publication_id FROM ops.active_publication")).scalar()
    conn.execute(text("UPDATE ops.active_publication SET publication_id=:id WHERE singleton"),
                 {"id": load_id})
    audit.record(conn, "load.activated", "load", load_id,
                 before={"active": str(before) if before else None},
                 after={"active": load_id, "as_of": str(pub["as_of"])}, reason=reason)
    from app.lenses import schedule_runs

    schedule_runs(pub, "system:lens")
    return {"id": load_id, "asOf": str(pub["as_of"]), "label": pub["label"], "active": True}


def source_changes() -> list[dict]:
    pub = db.publication()
    if not pub:
        return []
    rows = db.all_rows(
        """SELECT id,kind,subject,detail,measures,status,created_at FROM ops.watch_items
           WHERE batch_id=:b ORDER BY status DESC, id""", {"b": pub["batch_id"]})
    return [{"id": r["id"], "kind": r["kind"], "subject": r["subject"], "detail": r["detail"],
             "kpis": list(r["measures"] or []), "status": r["status"], "at": r["created_at"]}
            for r in rows]


def explain_change(conn, actor: Actor, item_id: int, reason: str | None) -> dict:
    reason = reason_of(reason)
    row = conn.execute(text(
        "SELECT id,status,subject FROM ops.watch_items WHERE id=:id FOR UPDATE"),
        {"id": item_id}).mappings().first()
    if row is None:
        raise DataError("not_found")
    if row["status"] == "explained":
        raise DataError("has_decision", "This change is already explained.")
    conn.execute(text("UPDATE ops.watch_items SET status='explained' WHERE id=:id"), {"id": item_id})
    audit.record(conn, "source_change.explained", "source_change", item_id,
                 before={"status": row["status"]}, after={"status": "explained"}, reason=reason)
    clear_review_cache()
    return {"id": item_id, "status": "explained"}


# -- the refresh schedule --------------------------------------------------------------------
def schedule() -> list[dict]:
    rows = db.all_rows("SELECT * FROM ops.connections ORDER BY name")
    return [{"id": str(r["id"]), "name": r["name"], "connector": r["connector"],
             "connectorName": CONNECTORS.get(r["connector"], {}).get("name"),
             "schedule": r["schedule"], "scheduleTime": r["schedule_time"], "enabled": r["enabled"],
             "status": r["status"], "nextRunAt": r["next_run_at"], "lastRunAt": r["last_run_at"],
             "syncs": CONNECTORS.get(r["connector"], {}).get("syncs", False)} for r in rows]


def set_schedule(conn, actor: Actor, connection_id: str, body: dict) -> dict:
    reason = reason_of(body.get("reason"))
    row = conn.execute(text("SELECT * FROM ops.connections WHERE id=:id FOR UPDATE"),
                       {"id": connection_id}).mappings().first()
    if row is None:
        raise DataError("not_found")
    enabled = bool(body["enabled"])
    due = next_run(body["schedule"], body["scheduleTime"]) if enabled else None
    conn.execute(text(
        """UPDATE ops.connections SET schedule=:s, schedule_time=:t, enabled=:e, next_run_at=:n,
               updated_at=now() WHERE id=:id"""),
        {"s": body["schedule"], "t": body["scheduleTime"], "e": enabled, "n": due, "id": connection_id})
    audit.record(conn, "schedule.changed", "connection", connection_id,
                 before={"schedule": row["schedule"], "scheduleTime": row["schedule_time"],
                         "enabled": row["enabled"]},
                 after={"schedule": body["schedule"], "scheduleTime": body["scheduleTime"],
                        "enabled": enabled}, reason=reason)
    return {"id": connection_id, "schedule": body["schedule"], "scheduleTime": body["scheduleTime"],
        "enabled": enabled, "nextRunAt": due}


# -- mappings: suggestions only --------------------------------------------------------------
def fold(value: str) -> str:
    text_ = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", text_).strip()


def mapping_suggestions(brain_org, mapped: set[tuple[str, str]], businesses: list[str],
                        projects: list[dict]) -> dict:
    """Brain's companies and projects against the data's businesses and project codes. A name that
    matches is a suggestion and nothing more: it changes no access until a person accepts it
    (a mapping change with a reason). Mapped places are left out."""
    by_business = {fold(b): b for b in businesses}
    by_project = {}
    for p in projects:
        by_project.setdefault(fold(p["name"]), []).append(p)
    out = []
    for c in brain_org.companies:
        if ("company", c.id) in mapped:
            continue
        match = by_business.get(fold(c.name))
        out.append({"kind": "company", "brainId": c.id, "name": c.name,
                    "suggestion": {"business": match} if match else None})
    for p in brain_org.projects:
        if ("project", p.id) in mapped or p.archived:
            continue
        found = by_project.get(fold(p.name))
        out.append({"kind": "project", "brainId": p.id, "name": p.name,
                    "suggestion": {"business": found[0]["company"],
                                   "projects": [f["code"] for f in found]} if found else None})
    return {"items": out}
