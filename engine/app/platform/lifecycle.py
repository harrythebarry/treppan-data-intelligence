"""The lifecycle of an object a person can change: who made it, its version, soft delete and
restore within 30 days, and the purge after. Records are never deleted.

A module's table:

    CREATE TABLE di.boards_boards (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        title text NOT NULL,
        {LIFECYCLE_COLUMNS}
    );

and at import of its service: `register("board", "di.boards_boards")`, with `is_record=` an SQL
condition on the row when some rows are records (a closed room, a decided case), and with
`is_private=` when some rows do not exist for anybody but their own people (a claim made in a
room): Recently deleted then shows such a row only to the person who deleted it.

The audit is read by people who may open no figure, and a row can hold one (an alert's line, a
task's target, the figure something started from). So it never gets the row: it keeps the name
without its figures, the version and which columns changed, and of a private row only that it
changed.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta

from sqlalchemy import text

from app.platform import audit
from app.platform.actor import current_actor
from app.platform.errors import DataError
from app.platform.http import check_version
from app.platform.outbox import without_figures

RESTORE_DAYS = 30
LIFECYCLE_COLUMNS = """created_by text NOT NULL,
        created_at timestamptz NOT NULL DEFAULT now(),
        updated_at timestamptz NOT NULL DEFAULT now(),
        deleted_at timestamptz,
        deleted_by text,
        version integer NOT NULL DEFAULT 1"""
COLUMNS = ("created_by", "created_at", "updated_at", "deleted_at", "deleted_by", "version")


@dataclass(frozen=True)
class Deletable:
    type: str            # the app's DeletableType: board, page, lens, alert, room, ...
    table: str           # schema-qualified, in the di schema
    is_record: str | None = None   # SQL condition on the row that makes it a record
    name_column: str | None = None  # a name for people, for "Recently deleted"
    is_private: str | None = None   # SQL condition on the row that hides it from administrators


REGISTRY: dict[str, Deletable] = {}


def register(type_: str, table: str, is_record: str | None = None,
             name_column: str | None = None, is_private: str | None = None) -> Deletable:
    if not table.startswith("di.") or not table.replace(".", "_").replace("_", "").isalnum():
        raise ValueError("lifecycle tables live in the di schema")
    entry = Deletable(type_, table, is_record, name_column, is_private)
    REGISTRY[type_] = entry
    return entry


def _entry(type_: str) -> Deletable:
    if type_ not in REGISTRY:
        raise LookupError(f"{type_!r} is not registered as deletable")
    return REGISTRY[type_]


def lifecycle_of(row: dict) -> dict:
    """The app's Lifecycle fields from a row."""
    out = {"createdBy": row["created_by"], "createdAt": row["created_at"],
           "updatedAt": row["updated_at"], "version": row["version"]}
    if row.get("deleted_at"):
        out.update(deletedAt=row["deleted_at"], deletedBy=row["deleted_by"])
    return out


def is_private(conn, type_: str, object_id) -> bool:
    """Whether this row exists only for its own people. Unknown counts as private."""
    entry = _entry(type_)
    if not entry.is_private:
        return False
    return conn.execute(text(
        f"SELECT COALESCE(({entry.is_private}), true) FROM {entry.table} WHERE id=:id"),
        {"id": object_id}).scalar() is not False


def _record(conn, type_: str, what: str, object_id, before: dict, after: dict,
            reason: str | None, private: bool) -> None:
    """Audit a change, never with what the row holds (see above)."""
    if private or is_private(conn, type_, object_id):
        before = after = reason = None
    else:
        changed = sorted(k for k in after if k not in COLUMNS and after[k] != before.get(k))
        before, after = _said(type_, before), _said(type_, after)
        if changed:
            after["changed"] = changed
    audit.record(conn, f"{type_}.{what}", type_, object_id, before=before, after=after,
                 reason=reason)


def _said(type_: str, row: dict) -> dict:
    name = _entry(type_).name_column
    said = {"name": without_figures(str(row[name]))} if name and row.get(name) else {}
    return said | {"version": row["version"]}


def fetch(conn, type_: str, object_id, include_deleted: bool = False,
          for_update: bool = False) -> dict | None:
    entry = _entry(type_)
    record = f", ({entry.is_record}) AS is_record" if entry.is_record else ", false AS is_record"
    sql = f"SELECT *{record} FROM {entry.table} WHERE id=:id"
    if not include_deleted:
        sql += " AND deleted_at IS NULL"
    if for_update:
        sql += " FOR UPDATE"
    row = conn.execute(text(sql), {"id": object_id}).mappings().first()
    return dict(row) if row else None


def update(conn, type_: str, object_id, expected_version: int, values: dict,
           present=None, reason: str | None = None) -> dict:
    """Change columns of a live object at the expected version; audited. Answers the new row.
    A stale version raises version_conflict with the object as it is now."""
    entry = _entry(type_)
    before = check_version(fetch(conn, type_, object_id, for_update=True), expected_version,
                           present)
    if before.pop("is_record"):
        raise DataError("is_record", "A record is not changed.")
    private = is_private(conn, type_, object_id)
    columns = ", ".join(f"{name}=:v_{name}" for name in values)
    params = {f"v_{k}": v for k, v in values.items()} | {"id": object_id}
    sets = (columns + ", " if columns else "") + "version=version+1, updated_at=now()"
    row = conn.execute(text(f"UPDATE {entry.table} SET {sets} WHERE id=:id RETURNING *"),
                       params).mappings().one()
    after = dict(row)
    _record(conn, type_, "updated", object_id, before, after, reason, private)
    return after


def soft_delete(conn, type_: str, object_id, expected_version: int, present=None,
                reason: str | None = None) -> dict:
    """Soft-delete; answers the app's SoftDeleted. A record answers 409 is_record."""
    entry = _entry(type_)
    actor = current_actor()
    row = check_version(fetch(conn, type_, object_id, for_update=True), expected_version,
                        present)
    if row.pop("is_record"):
        raise DataError("is_record", "A record is never deleted.")
    private = is_private(conn, type_, object_id)
    after = conn.execute(text(
        f"""UPDATE {entry.table} SET deleted_at=now(), deleted_by=:by, version=version+1,
            updated_at=now() WHERE id=:id RETURNING *"""),
        {"id": object_id, "by": actor.id}).mappings().one()
    _record(conn, type_, "deleted", object_id, row, dict(after), reason, private)
    return {"type": type_, "id": str(object_id),
            "restoreUntil": after["deleted_at"] + timedelta(days=RESTORE_DAYS)}


def restore(conn, type_: str, object_id, reason: str | None = None) -> dict:
    """Restore within 30 days; after that the object is not found."""
    entry = _entry(type_)
    row = fetch(conn, type_, object_id, include_deleted=True, for_update=True)
    if row is None or row["deleted_at"] is None:
        raise DataError("not_found")
    private = is_private(conn, type_, object_id)
    alive = conn.execute(text(
        f"""UPDATE {entry.table} SET deleted_at=NULL, deleted_by=NULL, version=version+1,
            updated_at=now() WHERE id=:id
            AND deleted_at > now() - make_interval(days => :days) RETURNING *"""),
        {"id": object_id, "days": RESTORE_DAYS}).mappings().first()
    if alive is None:
        raise DataError("not_found", "Its 30 days have passed.")
    row.pop("is_record", None)
    _record(conn, type_, "restored", object_id, row, dict(alive), reason, private)
    return dict(alive)


def purge(conn) -> dict[str, int]:
    """Delete what was soft-deleted more than 30 days ago, never a record. Run by the worker."""
    counts = {}
    for entry in REGISTRY.values():
        keep = f" AND NOT ({entry.is_record})" if entry.is_record else ""
        counts[entry.type] = conn.execute(text(
            f"""DELETE FROM {entry.table} WHERE deleted_at IS NOT NULL
                AND deleted_at <= now() - make_interval(days => :days){keep}"""),
            {"days": RESTORE_DAYS}).rowcount
    return counts


def housekeeping() -> dict:
    """The worker's periodic platform upkeep, as system:schedule: the 30-day purge and the
    expiry of idempotency keys after a day. Returns the counts."""
    from app.db import engine
    from app.platform.actor import acting_as, system_actor
    from app.platform.http import purge_idempotency

    with acting_as(system_actor("system:schedule")):
        with engine().begin() as conn:
            counts = purge(conn)
            counts["idempotency_keys"] = purge_idempotency(conn)
    return counts
