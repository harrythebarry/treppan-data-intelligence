"""How we will know a task is done: what to look for, where, by when, and who can confirm. One for each task, whatever
raised it. Its owner or its raiser writes it; each earlier version is kept."""

from __future__ import annotations

import json
from collections.abc import Mapping
from datetime import date
from typing import Any, get_args

from sqlalchemy import text

from app.db import all_rows, one
from app.platform import audit, lifecycle
from app.platform.actor import Actor
from app.platform.errors import DataError
from app.platform.http import check_version
from app.platform.outbox import has_figure, without_figures

from . import board
from .schemas import DraftedFrom, SourceKind

lifecycle.register("evidence_description", "di.evidence_descriptions", name_column="name")
LABELS = {"figure": "The figure", "bank": "Bank lines", "ledger": "The ledger", "mail": "Mail",
          "documents": "The project’s documents", "meeting": "Meeting minutes", "whatsapp": "WhatsApp groups",
          "portal": "A portal’s confirmation", "approvals": "The approval record", "other": "Not searchable: who can confirm"}
KINDS = get_args(SourceKind)


def places(raw: Any) -> list[dict]:
    """Where to look, from whatever the raise-task form kept."""
    out = []
    for item in raw if isinstance(raw, list) else []:
        kind = item.get("kind") if isinstance(item, Mapping) else item
        if kind in KINDS and kind not in [o["kind"] for o in out]:
            label = item.get("label") if isinstance(item, Mapping) else None
            out.append({"kind": kind, "label": without_figures(str(label or ""))[:120] or LABELS[kind]})
    return out


def from_link(link: Mapping) -> dict | None:
    """The description a task was raised with, until somebody changes it."""
    held = link["evidence"] or {}
    what = without_figures(str(held.get("what") or ""))
    if not what:
        return None
    try:
        by = date.fromisoformat(str(held.get("by"))[:10]) if held.get("by") else link["due"]
    except ValueError:
        by = link["due"]
    drafted = held.get("draftedFrom")
    return {"id": link["task_id"], "what": what, "by_when": by, "confirm": held.get("confirm") or None,
            "places": places(held.get("where")) or [{"kind": "figure", "label": LABELS["figure"]}],
            "drafted_from": drafted if drafted in get_args(DraftedFrom) else "figure", "playbook_id": link["playbook"],
            "updated_by": link["raiser"], "created_by": link["raiser"], "created_at": link["created_at"],
            "updated_at": link["created_at"], "version": 1, "deleted_at": None, "deleted_by": None}


def held(task_id: str, conn=None, for_update: bool = False) -> dict | None:
    """The stored row, deleted or not."""
    lock = " FOR UPDATE" if for_update else ""
    row = one(f"SELECT * FROM di.evidence_descriptions WHERE id=:t{lock}", {"t": task_id}, conn)
    return dict(row) if row else None


def current(t: Mapping, conn=None) -> dict | None:
    row = held(t["id"], conn)
    if row is None:
        return from_link(t["link"]) if t["link"] else None
    return None if row["deleted_at"] else row


def keep(conn, t: Mapping) -> dict | None:
    """Store the description a task was raised with, so that the playbook's uses and the record count it."""
    row = held(t["id"], conn)
    if row or not t["link"]:
        return current(t, conn)
    if first := from_link(t["link"]):
        put(conn, t, first)
    return current(t, conn)


def put(conn, t: Mapping, d: Mapping) -> None:
    conn.execute(text("""INSERT INTO di.evidence_descriptions(id,name,what,places,by_when,confirm,drafted_from,playbook_id,
                            updated_by,created_by) VALUES(:id,:n,:what,CAST(:p AS jsonb),:by,:c,:d,:pb,:u,:cb)
                         ON CONFLICT (id) DO NOTHING"""),
                 {"id": t["id"], "n": name_of(t), "what": d["what"], "p": json.dumps(d["places"], ensure_ascii=False),
                  "by": d["by_when"], "c": d["confirm"], "d": d["drafted_from"], "pb": d["playbook_id"],
                  "u": d["updated_by"], "cb": d["created_by"]})


def name_of(t: Mapping) -> str:
    return f"How we will know it is done: {without_figures(t['title'])}"[:200]


def present(row: Mapping) -> dict:
    out = {"task": row["id"], "what": row["what"], "where": row["places"], "draftedFrom": row["drafted_from"],
           "updatedBy": row["updated_by"] or row["created_by"], **lifecycle.lifecycle_of(row)}
    if row["by_when"]:
        out["by"] = row["by_when"].isoformat()
    if row["confirm"]:
        out["confirm"] = row["confirm"]
    if row["playbook_id"]:
        out["playbook"] = row["playbook_id"]
    return out


def history(task_id: str) -> list[dict]:
    return [{"at": r["at"], "by": r["written_by"], **r["content"]} for r in all_rows(
        "SELECT * FROM di.evidence_description_versions WHERE task_id=:t ORDER BY id DESC", {"t": task_id})]


def keep_version(conn, row: Mapping) -> None:
    content = {"what": row["what"], "where": row["places"]}
    if row["by_when"]:
        content["until"] = row["by_when"].isoformat()
    if row["confirm"]:
        content["confirm"] = row["confirm"]
    conn.execute(text("""INSERT INTO di.evidence_description_versions(task_id,written_by,content)
                         VALUES(:t,:b,CAST(:c AS jsonb))"""),
                 {"t": row["id"], "b": row["updated_by"] or row["created_by"], "c": json.dumps(content, ensure_ascii=False)})


# -- changing ------------------------------------------------------------------------------------------
def may_write(actor: Actor, t: Mapping) -> bool:
    return actor.id in (t["owner"], t["raiser"])


def ensure_writer(actor: Actor, t: Mapping) -> None:
    if not may_write(actor, t):
        raise DataError("forbidden", "Only the task’s owner or raiser can change how it will be checked.")


def checked(body: Mapping) -> dict:
    """Names and facts in words. A figure belongs on the task's KPI, where access rules apply to it."""
    if not body["what"]:
        raise DataError("invalid", "Say what to look for.")
    if not body["where"]:
        raise DataError("invalid", "Say where to look.")
    if has_figure(body["what"]) or any(has_figure(w["label"]) for w in body["where"]):
        raise DataError("invalid", "Name the fact in words, never a figure: the target sits on the task’s KPI.")
    if len({w["kind"] for w in body["where"]}) != len(body["where"]):
        raise DataError("invalid", "Name each place once.")
    return {"what": body["what"], "places": body["where"], "by_when": body.get("by"), "confirm": body.get("confirm") or None,
            "drafted_from": body.get("draftedFrom") or "manual", "playbook_id": body.get("playbook")}


def save(conn, actor: Actor, t: Mapping, body: Mapping, version: int | None) -> dict:
    """Write or change it. `version` is the one the caller read; without one, only a first description is written."""
    ensure_writer(actor, t)
    new = checked(body)
    if new["playbook_id"] and not one("SELECT 1 AS x FROM di.evidence_playbooks WHERE id=:p AND deleted_at IS NULL",
                                      {"p": new["playbook_id"]}, conn):
        raise DataError("invalid", "No such playbook.")
    board.remember(conn, t)
    keep(conn, t)
    row = held(t["id"], conn, for_update=True)
    if row is None:
        put(conn, t, {**new, "updated_by": actor.id, "created_by": actor.id})
        audit.record(conn, "evidence_description.created", "evidence_description", t["id"], after=said(new))
        return present(held(t["id"], conn))
    if not row["deleted_at"]:
        if version is None:
            raise DataError("version_conflict", "Somebody wrote this while you were here.", current=present(row))
        check_version(row, version, present)
        keep_version(conn, row)
        if new["drafted_from"] == "manual":
            new["drafted_from"] = row["drafted_from"]        # editing a draft does not change where it came from
        new["playbook_id"] = new["playbook_id"] or row["playbook_id"]
    values = {**new, "places": json.dumps(new["places"], ensure_ascii=False), "u": actor.id, "id": t["id"]}
    conn.execute(text("""UPDATE di.evidence_descriptions SET what=:what, places=CAST(:places AS jsonb), by_when=:by_when,
                            confirm=:confirm, drafted_from=:drafted_from, playbook_id=:playbook_id, updated_by=:u,
                            deleted_at=NULL, deleted_by=NULL, version=version+1, updated_at=now() WHERE id=:id"""), values)
    audit.record(conn, "evidence_description.edited", "evidence_description", t["id"],
                 before=None if row["deleted_at"] else said(row), after=said(new))
    return present(held(t["id"], conn))


def said(row: Mapping) -> dict:
    return {"what": row["what"], "where": [w["kind"] for w in row["places"]], "confirm": row["confirm"]}


def remove(conn, actor: Actor, t: Mapping, version: int) -> dict:
    ensure_writer(actor, t)
    board.remember(conn, t)
    row = keep(conn, t)
    if row is None:
        raise DataError("not_found", "The task has no description.")
    keep_version(conn, row)
    return lifecycle.soft_delete(conn, "evidence_description", t["id"], version, present)


def restore(conn, actor: Actor, t: Mapping) -> dict:
    ensure_writer(actor, t)
    return present(lifecycle.restore(conn, "evidence_description", t["id"]))


# -- drafting --------------------------------------------------------------------------------------------
KIND_OF_TASK = [("pb-submit", ("submit", "file", "lodge", "register")), ("pb-approve", ("approve", "sign", "authorise")),
                ("pb-pay", ("pay", "collect", "settle", "refund", "transfer")),
                ("pb-recon", ("reconcile", "match", "clear")),
                ("pb-send", ("send", "share", "email", "circulate", "forward", "issue"))]


def draft(t: Mapping, source: str = "manual") -> dict:
    """A first version from where the task came from and what it asks for, for its raiser to read and save. Written by
    rule from the task's title: nothing is saved here and no model is asked."""
    out = {"draftedFrom": source, "confirm": t["owner"]}
    if t["due"]:
        out["by"] = t["due"].isoformat()
    if t["link"]:
        return {**out, "what": "The tracked figure reaches its target on two loads that agree.", "draftedFrom": "figure",
                "where": [{"kind": "figure", "label": LABELS["figure"]}]}
    first = {w.casefold().strip(".,:;") for w in t["title"].split()[:3]}
    chosen = next((id_ for id_, verbs in KIND_OF_TASK if first & set(verbs)), None)
    book = one("SELECT * FROM di.evidence_playbooks WHERE id=:p AND retired_at IS NULL AND deleted_at IS NULL",
               {"p": chosen}) if chosen else None
    if book:
        out |= {"what": book["what"], "where": book["places"], "playbook": book["id"]}
    else:
        out |= {"what": f"What was asked is done: {without_figures(t['title'])}.", "where": [
            {"kind": k, "label": LABELS[k]} for k in ("documents", "mail")]}
    if source == "meeting" and "meeting" not in [w["kind"] for w in out["where"]]:
        out["where"] = [*out["where"], {"kind": "meeting", "label": "The next meeting’s minutes"}]
    return out

