"""Watching conversations about a figure: rooms, what meetings say, tracked tasks, mail and WhatsApp groups. The owner is
told that something new is there, by its title, and only of what they may open: Brain answers as them, and a module's own
source (`register_source`) is asked as them. What was already there when the watch began is never news.

Live watches are looked at every few minutes; digests with the day's first load."""

from __future__ import annotations

import json
import logging
from collections.abc import Callable, Mapping
from datetime import UTC, datetime

from sqlalchemy import text

from app.brain import BrainError, BrainUnavailable, ContextQuery, brain
from app.db import all_rows, engine
from app.modules.figures import service as figures
from app.platform import audit, lifecycle
from app.platform.access import ensure_owner
from app.platform.actor import Actor, acting_as
from app.platform.errors import DataError
from app.platform.http import check_version

from . import attention
from .alerts import ANY
from .audience import Directory
from .words import plain

logger = logging.getLogger(__name__)
lifecycle.register("watch", "di.lens_watches", name_column="title")

BRAIN_KIND = {"meetings": "meeting", "mail": "mail", "whatsapp": "whatsapp"}
WORD = {"rooms": "Dataroom", "meetings": "Meeting", "tasks": "Task", "mail": "Mail", "whatsapp": "WhatsApp"}
LINK = "/data/lens/watches"

# (actor, kpi, slice or None for any) -> [{"id", "title", "link"}]: conversations of a module of this app.
Source = Callable[[Actor, str, "str | None"], "list[Mapping]"]
_sources: dict[str, Source] = {}


def register_source(name: str, source: Source) -> None:
    """A module answers for `rooms` or `tasks`: what the actor may open about a KPI and slice, newest first. An item's id
    changes when there is something new to say about it (a room's last message, a task's state)."""
    if name not in ("rooms", "tasks"):
        raise ValueError(f"{name!r} is not watched here")
    _sources[name] = source


def present(row: Mapping) -> dict:
    return {"id": str(row["id"]), "owner": row["owner"], "widget": row["widget"], "sources": row["sources"],
            "about": row["about"], "frequency": row["frequency"], **lifecycle.lifecycle_of(row)}


def watches(actor: Actor) -> list[dict]:
    return [present(r) for r in all_rows("""SELECT * FROM di.lens_watches WHERE owner=:me AND deleted_at IS NULL
                                            ORDER BY created_at, id""", {"me": actor.id})]


def checked(sources: list[str]) -> list[str]:
    if not sources:
        raise DataError("invalid", "Choose at least one place to watch.")
    return list(dict.fromkeys(sources))


def slice_of(about: str) -> str:
    if about in ("", ANY):
        return figures.GROUP
    return figures.locate(figures.active_load(), about)[0]


def create(conn, actor: Actor, body: Mapping) -> dict:
    w = figures.widget(actor, body["widget"])
    row = conn.execute(text("""INSERT INTO di.lens_watches(owner,widget,title,kpi,slice,sources,about,frequency,created_by)
                               VALUES(:me,:widget,:title,:kpi,:slice,CAST(:sources AS jsonb),:about,:frequency,:me)
                               RETURNING *"""),
                       {"me": actor.id, "widget": body["widget"], "title": f"Watching {w['title']}", "kpi": w["kpi"],
                        "slice": slice_of(body["about"]), "sources": json.dumps(checked(body["sources"])),
                        "about": body["about"] or ANY, "frequency": body["frequency"]}).mappings().one()
    audit.record(conn, "watch.created", "watch", row["id"], after=kept(row))
    return present(row)


def kept(row: Mapping) -> dict:
    return {k: row[k] for k in ("widget", "kpi", "slice", "sources", "frequency")}


def mine(conn, actor: Actor, watch_id: str, deleted: bool = False) -> dict:
    row = lifecycle.fetch(conn, "watch", watch_id, include_deleted=deleted, for_update=True)
    if row is None:
        raise DataError("not_found", "No such watch.")
    ensure_owner(actor, row["owner"])
    return row


def update(conn, actor: Actor, watch_id: str, patch: Mapping, version: int) -> dict:
    row = check_version(mine(conn, actor, watch_id), version, present)
    after = {k: row[k] for k in ("sources", "about", "frequency")} | {k: v for k, v in patch.items() if v is not None}
    new = conn.execute(text("""UPDATE di.lens_watches SET sources=CAST(:sources AS jsonb), about=:about, slice=:slice,
                                  frequency=:frequency, primed=primed AND sources @> CAST(:sources AS jsonb) AND about=:about,
                                  version=version+1, updated_at=now() WHERE id=:id RETURNING *"""),
                       {"sources": json.dumps(checked(after["sources"])), "about": after["about"] or ANY,
                        "slice": slice_of(after["about"]), "frequency": after["frequency"], "id": watch_id}).mappings().one()
    audit.record(conn, "watch.updated", "watch", watch_id, before=kept(row), after=kept(new))
    return present(new)


def remove(conn, actor: Actor, watch_id: str, version: int) -> dict:
    mine(conn, actor, watch_id)
    return lifecycle.soft_delete(conn, "watch", watch_id, version, present)


def restore(conn, actor: Actor, watch_id: str) -> dict:
    mine(conn, actor, watch_id, deleted=True)
    return present(lifecycle.restore(conn, "watch", watch_id))


# -- looking ------------------------------------------------------------------------------------
def look(actor: Actor, watch: Mapping) -> list[dict] | None:
    """What there is now, as {kind, id, title, link}; None when Brain could not be asked."""
    any_place = watch["slice"] == figures.GROUP
    out = []
    with acting_as(actor):
        for name in watch["sources"]:
            if name in _sources:
                out += [{"kind": name, **item} for item in _sources[name](actor, watch["kpi"],
                                                                         None if any_place else watch["slice"])]
        kinds = {BRAIN_KIND[s]: s for s in watch["sources"] if s in BRAIN_KIND}
        if not kinds:
            return out
        try:
            projects = () if any_place else tuple(
                p.id for p in brain().org().projects if figures.fold(p.name) == figures.fold(watch["slice"]))
            label = figures.kpi(actor, watch["kpi"])["label"]
            terms = (plain(label),) if projects else (plain(label), *(() if any_place else (watch["slice"],)))
            found = brain().context_search(actor.id, ContextQuery(project_ids=projects, terms=terms, kinds=tuple(kinds)))
        except (BrainError, BrainUnavailable):
            return None
    return out + [{"kind": kinds[i.kind], "id": i.id, "title": i.title, "link": i.link} for i in found.items
                  if i.kind in kinds]


def _still(actor: Actor, told: list[Mapping]) -> list[Mapping]:
    """A line of a watch names what it found. Something of this app must still be there for them; something of Brain's
    was named by Brain for them, and needs the figure they watch to be open."""
    rows = {str(w["id"]): w for w in all_rows("SELECT * FROM di.lens_watches WHERE id::text = ANY(:ids) AND owner=:me "
                                              "AND deleted_at IS NULL", {"ids": [r["object_id"] for r in told], "me": actor.id})}
    out = []
    for line in told:
        watch = rows.get(line["object_id"])
        if watch is None or not figures.sees(actor, watch["kpi"], watch["slice"]):
            continue
        kind, _, item = line["event_id"].removeprefix(f"evt_watch_{watch['id']}_").removesuffix(f":{actor.id}").partition("_")
        if kind in _sources:
            with acting_as(actor):
                there = _sources[kind](actor, watch["kpi"], None if watch["slice"] == figures.GROUP else watch["slice"])
            if item not in {str(i["id"]) for i in there}:
                continue
        out.append(line)
    return out


attention.register_still("watch", _still)


def run(frequency: str) -> int:
    """Look at every watch of this kind and tell its owner what is new. Returns how many were told."""
    people, told = Directory(), 0
    for watch in all_rows("SELECT * FROM di.lens_watches WHERE frequency=:f AND deleted_at IS NULL ORDER BY id",
                          {"f": frequency}):
        try:
            told += check(people.actor(watch["owner"]), watch)
        except Exception as error:  # noqa: BLE001 - one watch never stops the others
            logger.warning("watch_failed", extra={"watch": str(watch["id"]), "error_type": type(error).__name__})
    return told


def check(actor: Actor, watch: Mapping) -> int:
    found = look(actor, watch)
    if found is None:
        return 0
    with engine().begin() as conn:
        for item in found:
            conn.execute(text("""INSERT INTO di.lens_watch_items(watch_id,kind,item_id,title,link,told_at)
                                 VALUES(:w,:k,:i,:t,:l,CASE WHEN :primed THEN NULL ELSE now() END) ON CONFLICT DO NOTHING"""),
                         {"w": watch["id"], "k": item["kind"], "i": item["id"], "t": item["title"], "l": item.get("link"),
                          "primed": watch["primed"]})
        conn.execute(text("UPDATE di.lens_watches SET primed=true, checked_at=:at WHERE id=:id"),
                     {"at": datetime.now(UTC), "id": watch["id"]})
        new = conn.execute(text("""SELECT * FROM di.lens_watch_items WHERE watch_id=:w AND told_at IS NULL
                                   ORDER BY found_at, kind, item_id"""), {"w": watch["id"]}).mappings().all()
        if not new:
            return 0
        first, more = new[0], len(new) - 1
        words = f"{WORD[first['kind']]}: {plain(first['title'])}" + (", and more" if more else "")
        items = [attention.Item(event_id=f"evt_watch_{watch['id']}_{first['kind']}_{first['item_id']}", type="watch.found",
                                object_type="watch", object_id=str(watch["id"]), text=words[:300], link=LINK, severity=3,
                                tone="blue", kind="Watching", bundle=watch["frequency"] == "digest")]
        done = attention.tell(conn, watch["owner"], items)
        # Told, or over the day's five: either way it is no longer news tomorrow.
        conn.execute(text("UPDATE di.lens_watch_items SET told_at=now() WHERE watch_id=:w AND told_at IS NULL"),
                     {"w": watch["id"]})
        return len(done)
