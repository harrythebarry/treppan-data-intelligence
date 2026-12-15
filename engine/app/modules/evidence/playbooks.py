"""Evidence playbooks: how we will know a kind of task is done. A task that uses one keeps its own copy, so changing or
retiring a playbook changes no task. Retiring is not deleting: it is undone at any time."""

from __future__ import annotations

import json
from collections.abc import Mapping

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.db import all_rows, one
from app.platform import audit, lifecycle
from app.platform.actor import Actor
from app.platform.errors import DataError
from app.platform.http import check_version
from app.platform.outbox import has_figure

lifecycle.register("playbook", "di.evidence_playbooks", name_column="name")
USES = """(SELECT count(*) FROM di.evidence_descriptions d WHERE d.playbook_id=p.id AND d.deleted_at IS NULL)
          + (SELECT count(*) FROM di.tasks_links l WHERE l.playbook=p.id AND l.status='linked' AND l.deleted_at IS NULL
             AND NOT EXISTS (SELECT 1 FROM di.evidence_descriptions d WHERE d.id=l.task_id)) AS uses"""


def present(row: Mapping) -> dict:
    out = {"id": row["id"], "name": row["name"], "what": row["what"], "where": row["places"], "uses": row["uses"],
           **lifecycle.lifecycle_of(row)}
    if row["retired_at"]:
        out["retiredAt"] = row["retired_at"]
    return out


def listed(retired: bool = False) -> list[dict]:
    rows = all_rows(f"""SELECT p.*, {USES} FROM di.evidence_playbooks p WHERE deleted_at IS NULL
                        AND (:r OR retired_at IS NULL) ORDER BY name, id""", {"r": retired})
    return [present(r) for r in rows]


def get(conn, id_: str) -> dict:
    row = one(f"SELECT p.*, {USES} FROM di.evidence_playbooks p WHERE id=:i AND deleted_at IS NULL", {"i": id_}, conn)
    if row is None:
        raise DataError("not_found", "No such playbook.")
    return present(row)


def checked(body: Mapping) -> dict:
    out = {}
    if "name" in body:
        if not body["name"]:
            raise DataError("invalid", "A playbook needs a kind of task.")
        out["name"] = body["name"]
    if "what" in body:
        if not body["what"] or has_figure(body["what"]):
            raise DataError("invalid", "Say what to look for, in words, never a figure.")
        out["what"] = body["what"]
    if "where" in body:
        kinds = [w["kind"] for w in body["where"]]
        if not kinds or len(set(kinds)) != len(kinds) or any(has_figure(w["label"]) for w in body["where"]):
            raise DataError("invalid", "Say where to look: each place once, in words.")
        out["places"] = json.dumps(body["where"], ensure_ascii=False)
    return out


def named_once(conn, work, detail: str = "A playbook with that name exists."):
    try:
        with conn.begin_nested():
            return work()
    except IntegrityError as error:
        raise DataError("invalid", detail) from error


def create(conn, actor: Actor, body: Mapping) -> dict:
    new = checked(body)
    id_ = named_once(conn, lambda: conn.execute(text(
        """INSERT INTO di.evidence_playbooks(name,what,places,created_by) VALUES(:name,:what,CAST(:places AS jsonb),:by)
           RETURNING id"""), {**new, "by": actor.id}).scalar_one())
    audit.record(conn, "playbook.created", "playbook", id_, after={"name": new["name"]})
    return get(conn, id_)


def update(conn, id_: str, body: Mapping, version: int) -> dict:
    if get(conn, id_).get("retiredAt"):
        raise DataError("invalid", "Restore the playbook before editing it.")
    new = checked(body)
    sets = "".join(f"{k}={'CAST(:places AS jsonb)' if k == 'places' else ':' + k}, " for k in new)
    before = check_version(one("SELECT * FROM di.evidence_playbooks WHERE id=:i FOR UPDATE", {"i": id_}, conn), version,
                           lambda r: get(conn, id_))
    named_once(conn, lambda: conn.execute(text(
        f"UPDATE di.evidence_playbooks SET {sets}version=version+1, updated_at=now() WHERE id=:i"), {**new, "i": id_}))
    after = get(conn, id_)
    audit.record(conn, "playbook.updated", "playbook", id_, before={k: before[k] for k in ("name", "what")},
                 after={k: after[k] for k in ("name", "what")})
    return after


def retire(conn, actor: Actor, id_: str, version: int) -> dict:
    row = get(conn, id_)
    if row.get("retiredAt"):
        raise DataError("invalid", "It is already retired.")
    conn.execute(text("SELECT 1 FROM di.evidence_playbooks WHERE id=:i FOR UPDATE"), {"i": id_})
    done = conn.execute(text("""UPDATE di.evidence_playbooks SET retired_at=now(), retired_by=:b, version=version+1,
                                   updated_at=now() WHERE id=:i AND version=:v"""),
                        {"i": id_, "b": actor.id, "v": version}).rowcount
    if not done:
        raise DataError("version_conflict", current=get(conn, id_))
    audit.record(conn, "playbook.retired", "playbook", id_, before={"name": row["name"]})
    return get(conn, id_)


def restore(conn, id_: str) -> dict:
    row = get(conn, id_)
    if not row.get("retiredAt"):
        raise DataError("invalid", "This playbook is not retired.")
    named_once(conn, lambda: conn.execute(text(
        """UPDATE di.evidence_playbooks SET retired_at=NULL, retired_by=NULL, version=version+1, updated_at=now()
           WHERE id=:i"""), {"i": id_}), "A playbook with that name is in use: rename it before restoring this one.")
    audit.record(conn, "playbook.restored", "playbook", id_, after={"name": row["name"]})
    return get(conn, id_)
