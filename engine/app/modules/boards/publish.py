"""Publishing a board: a copy at a department, a company or the group, updated from its original, unpublished, and set
as the place's default. Also the original's version history and each person's saved filter sets.

A copy is read by the people of its place with their own access. It is never edited: the owner changes the original and
updates the copy. An unpublished copy keeps its row, so publishing there again brings back the same link and followers.
"""

from __future__ import annotations

import hashlib
import json

from sqlalchemy import text

from app.modules.figures.widgets import TRACKED_PREFIX
from app.platform import audit, lifecycle, outbox
from app.platform.actor import Actor
from app.platform.errors import DataError
from app.platform.http import check_version
from app.platform.people import actor_for_person

from . import places, store, tiles
from .service import a_title, refuse_view
from .store import changing, find, row, rows, shown

MOST_FOLLOWERS_TOLD = 200


def _source(conn, actor: Actor, board_id: str) -> dict:
    refuse_view(board_id)
    b = find(conn, actor, board_id, for_update=True)
    store.ensure_editor(actor, b)
    return b


def _finance_tiles(conn, board_id: str) -> list[dict]:
    placed = [t["widget"] for p in store.layout(conn, [board_id])[board_id] for t in p["tiles"]]
    return list(tiles.definitions(placed).values())


def audience(conn, actor: Actor, board_id: str, scope: str, ref: str | None) -> dict:
    """Before publishing: who would see it there and how many of them would see none of its figures."""
    refuse_view(board_id)
    b = find(conn, actor, board_id)
    store.ensure_editor(actor, b)
    places.ensure_may_publish(actor, scope, ref)
    return {"name": places.name_of(scope, ref),
            **places.audience(actor, scope, ref, _finance_tiles(conn, board_id))}


def publish(conn, actor: Actor, board_id: str, scope: str, ref: str | None, version: int) -> dict:
    """Publish to a place, or bring the copy there up to date. Answers the copy and its audience."""
    b = _source(conn, actor, board_id)
    check_version(b, version, lambda x: store.present(conn, actor, x))
    places.ensure_may_publish(actor, scope, ref)
    pages = store.layout(conn, [board_id])[board_id]
    if not any(p["tiles"] for p in pages):
        raise DataError("invalid", "Add a tile before you publish it.")
    held = row(conn, """SELECT * FROM di.boards_boards WHERE published_from=:s AND scope=:scope
                        AND COALESCE(scope_ref, '')=:ref AND deleted_at IS NULL FOR UPDATE""",
               s=board_id, scope=scope, ref=ref or "")
    first = held is None or held["unpublished_at"] is not None
    if held is None:
        copy_id = row(conn, """INSERT INTO di.boards_boards(title, owner, scope, scope_ref, published_from, created_by)
                               VALUES(:t, :o, :scope, :ref, :s, :me) RETURNING id""",
                      t=b["title"], o=b["owner"], scope=scope, ref=ref, s=board_id, me=actor.id)["id"]
    else:
        copy_id = held["id"]
    conn.execute(text("""UPDATE di.boards_boards SET title=:t, description=:d, owner=:o, certified_by=:c,
                         certified_at=:ca, published_version=:v, published_at=now(), unpublished_at=NULL,
                         is_default = is_default AND unpublished_at IS NULL WHERE id=:id"""),
                 {"t": b["title"], "d": b["description"], "o": b["owner"], "c": b["certified_by"],
                  "ca": b["certified_at"], "v": b["version"], "id": copy_id})
    # The copy's pages and tiles keep their ids from one update to the next.
    conn.execute(text("DELETE FROM di.boards_pages WHERE board_id=:id"), {"id": copy_id})
    for p in pages:
        page = store.add_page(conn, actor, copy_id, p["name"], p["filters"], _copy_of("pg", copy_id, p["id"]))
        if p["id"] == b["default_page"]:
            conn.execute(text("UPDATE di.boards_boards SET default_page=:p WHERE id=:id"), {"p": page, "id": copy_id})
        for t in p["tiles"]:
            if t["widget"].startswith(TRACKED_PREFIX):
                continue            # a figure of the owner's own task opens for nobody else
            store.add_tile(conn, actor, copy_id, page, t["widget"], t["size"], t["name"], t["own_filters"],
                           _copy_of("tl", copy_id, t["id"]))
    store.touch(conn, copy_id, "board.published" if first else "board.copy_updated")
    audit.record(conn, "board.published" if first else "board.copy_updated", "board", copy_id,
                 after={"from": board_id, "scope": scope, "scopeRef": ref, "version": b["version"]})
    if not first:
        tell_followers(conn, actor, copy_id, "board.updated", f"“{b['title']}” was updated.")
    return {"board": shown(conn, actor, copy_id),
            "audience": places.audience(actor, scope, ref, _finance_tiles(conn, copy_id))}


def _copy_of(prefix: str, copy_id: str, source_id: str) -> str:
    return f"{prefix}-{hashlib.sha256(f'{copy_id}:{source_id}'.encode()).hexdigest()[:32]}"


def tell_followers(conn, actor: Actor, board_id: str, type_: str, words: str, link: bool = True) -> int:
    """Tell the people who follow a published board, if they can still open it. Names only."""
    b = row(conn, "SELECT * FROM di.boards_boards WHERE id=:id", id=board_id)
    people = [r["person"] for r in rows(conn, "SELECT person FROM di.boards_follows WHERE board_id=:b AND person<>:me "
                                              "ORDER BY at LIMIT :n", b=board_id, me=actor.id, n=MOST_FOLLOWERS_TOLD)]
    to = [p for p in people if (reader := actor_for_person(p)).has("boards") and store.may_open(reader, b)]
    if to:
        outbox.emit(conn, type_, to, "board", board_id, words, link=f"/data/boards/{board_id}" if link else None,
                    id_=f"evt_{type_.replace('.', '_')}_{board_id}_v{b['version']}")
    return len(to)


def _copy(conn, actor: Actor, copy_id: str) -> dict:
    """A published copy this person may manage: its owner, or who publishes at that place."""
    refuse_view(copy_id)
    b = row(conn, f"SELECT * FROM di.boards_boards WHERE id=:id AND {store.LIVE} FOR UPDATE", id=copy_id)
    if b is None or not (store.may_open(actor, b) or (
            b["scope"] != "mine" and places.may_publish(actor, b["scope"], b["scope_ref"]))):
        raise DataError("not_found", "No such board.")
    if not b["published_from"]:
        raise DataError("invalid", "It is not a published copy.")
    return b


def unpublish(conn, actor: Actor, copy_id: str, version: int) -> dict:
    b = _copy(conn, actor, copy_id)
    if b["owner"] != actor.id and not places.may_publish(actor, b["scope"], b["scope_ref"]):
        raise DataError("forbidden", "Only its owner, or someone who publishes there, can unpublish it.")
    check_version(b, version, lambda x: store.present(conn, actor, x))
    tell_followers(conn, actor, copy_id, "board.unpublished", f"“{b['title']}” is no longer published.", link=False)
    conn.execute(text("""UPDATE di.boards_boards SET unpublished_at=now(), is_default=false, version=version+1,
                         updated_at=now() WHERE id=:id"""), {"id": copy_id})
    audit.record(conn, "board.unpublished", "board", copy_id,
                 before={"scope": b["scope"], "scopeRef": b["scope_ref"], "from": b["published_from"]})
    return {"id": copy_id, "unpublished": True}


def set_default(conn, actor: Actor, copy_id: str, on: bool, version: int) -> dict:
    """The board people of a place see first. One for each place."""
    b = _copy(conn, actor, copy_id)
    places.ensure_may_publish(actor, b["scope"], b["scope_ref"])
    check_version(b, version, lambda x: store.present(conn, actor, x))
    before = row(conn, """SELECT id FROM di.boards_boards WHERE is_default AND scope=:s AND COALESCE(scope_ref,'')=:r
                          AND unpublished_at IS NULL AND deleted_at IS NULL FOR UPDATE""",
                 s=b["scope"], r=b["scope_ref"] or "")
    if before and before["id"] != copy_id and on:
        conn.execute(text("UPDATE di.boards_boards SET is_default=false, version=version+1, updated_at=now() "
                          "WHERE id=:id"), {"id": before["id"]})
    conn.execute(text("UPDATE di.boards_boards SET is_default=:on, version=version+1, updated_at=now() WHERE id=:id"),
                 {"on": on, "id": copy_id})
    audit.record(conn, "board.default_set" if on else "board.default_cleared", "board", copy_id,
                 before={"default": before["id"] if before else None}, after={"default": copy_id if on else None})
    return shown(conn, actor, copy_id) if store.may_open(actor, b) else {"id": copy_id, "isDefault": on}


def copies(conn, actor: Actor, board_id: str) -> list[dict]:
    """Where a board of theirs is published now, and whether each copy is behind it."""
    refuse_view(board_id)
    b = find(conn, actor, board_id)
    if b["owner"] != actor.id:
        raise DataError("not_owner", "Only its owner sees where it is published.")
    return store.present_many(conn, actor, rows(
        conn, f"SELECT * FROM di.boards_boards WHERE published_from=:id AND {store.LIVE} ORDER BY published_at",
        id=board_id))


# -- version history ------------------------------------------------------------------------------
def versions(conn, actor: Actor, board_id: str, limit: int = 100) -> list[dict]:
    """The layouts a board of theirs has had, newest first."""
    refuse_view(board_id)
    store.ensure_editor(actor, find(conn, actor, board_id))
    return [{"version": r["version"], "action": r["action"], "by": r["made_by"], "at": r["at"],
             "pages": [{"name": p["name"], "tiles": [t["name"] for t in p["tiles"]]} for p in r["layout"]]}
            for r in rows(conn, """SELECT * FROM di.boards_versions WHERE board_id=:b ORDER BY version DESC
                                   LIMIT :n""", b=board_id, n=limit)]


def restore_version(conn, actor: Actor, board_id: str, wanted: int, version: int) -> dict:
    """Put the pages and tiles back as they were at an earlier version. What is on the board now and was not then goes
    to Recently deleted, so this too can be undone. The title stays."""
    refuse_view(board_id)
    with changing(conn, actor, board_id, version, "board.layout_restored") as b:
        kept = row(conn, "SELECT * FROM di.boards_versions WHERE board_id=:b AND version=:v", b=board_id, v=wanted)
        if kept is None:
            raise DataError("not_found", "No such version.")
        then = kept["layout"]
        want_pages = {p["id"] for p in then}
        want_tiles = {t["id"] for p in then for t in p["tiles"]}
        if not want_pages:
            raise DataError("invalid", "That version had no page.")
        now = store.layout(conn, [board_id])[board_id]
        for p in now:
            for t in p["tiles"]:
                if t["id"] not in want_tiles and p["id"] in want_pages:
                    lifecycle.soft_delete(conn, "widget_ref", t["id"], t["version"])
            if p["id"] not in want_pages:
                lifecycle.soft_delete(conn, "page", p["id"], p["version"])
        for p in then:
            values = {"id": p["id"], "b": board_id, "n": p["name"], "pos": p["position"],
                      "f": json.dumps(p["filters"]), "by": actor.id}
            conn.execute(text(
                """INSERT INTO di.boards_pages(id, board_id, name, position, filters, created_by)
                   VALUES(:id, :b, :n, :pos, CAST(:f AS jsonb), :by)
                   ON CONFLICT (id) DO UPDATE SET name=EXCLUDED.name, position=EXCLUDED.position,
                       filters=EXCLUDED.filters, deleted_at=NULL, deleted_by=NULL, updated_at=now(),
                       version=di.boards_pages.version+1"""), values)
            for t in p["tiles"]:
                conn.execute(text(
                    """INSERT INTO di.boards_tiles(id, board_id, page_id, widget, name, size, position, own_filters,
                                                   created_by)
                       VALUES(:id, :b, :p, :w, :n, :s, :pos, CAST(:f AS jsonb), :by)
                       ON CONFLICT (id) DO UPDATE SET page_id=EXCLUDED.page_id, widget=EXCLUDED.widget,
                           name=EXCLUDED.name, size=EXCLUDED.size, position=EXCLUDED.position,
                           own_filters=EXCLUDED.own_filters, deleted_at=NULL, deleted_by=NULL, updated_at=now(),
                           version=di.boards_tiles.version+1"""),
                    {"id": t["id"], "b": board_id, "p": p["id"], "w": t["widget"], "n": t["name"], "s": t["size"],
                     "pos": t["position"], "by": actor.id,
                     "f": json.dumps(t["own_filters"]) if t["own_filters"] else None})
        store.keep_certified(conn, b, [t["widget"] for p in then for t in p["tiles"]])
        audit.record(conn, "board.layout_restored", "board", board_id, before={"version": b["version"]},
                     after={"version": wanted})
    return shown(conn, actor, board_id)


# -- saved filter sets (each person's own, on any board they may open) ----------------------------------
def _set(r: dict) -> dict:
    return {"id": r["id"], "name": r["name"], "filters": r["filters"], "version": r["version"]}


def _openable(conn, actor: Actor, board_id: str) -> None:
    from .service import board

    board(actor, board_id, conn)


def filter_sets(conn, actor: Actor, board_id: str) -> list[dict]:
    _openable(conn, actor, board_id)
    return [_set(r) for r in rows(conn, """SELECT * FROM di.boards_filter_sets WHERE board_id=:b AND created_by=:me
                                           AND deleted_at IS NULL ORDER BY name, id""", b=board_id, me=actor.id)]


def _clean(filters: dict) -> dict:
    out = {k: v for k, v in (filters or {}).items() if v}
    if not out:
        raise DataError("invalid", "Choose a filter first.")
    return out


def save_filters(conn, actor: Actor, board_id: str, name: str, filters: dict) -> dict:
    _openable(conn, actor, board_id)
    name = a_title(name, "Give the set a name.", "name")
    made = row(conn, """INSERT INTO di.boards_filter_sets(board_id, name, filters, created_by)
                        VALUES(:b, :n, CAST(:f AS jsonb), :me) RETURNING *""",
               b=board_id, n=name, f=json.dumps(_clean(filters)), me=actor.id)
    audit.record(conn, "filter_set.created", "filter_set", made["id"], after=made)
    return _set(made)


def _own_set(conn, actor: Actor, board_id: str, set_id: str, deleted: bool = False) -> dict:
    held = lifecycle.fetch(conn, "filter_set", set_id, include_deleted=deleted)
    if held is None or held["created_by"] != actor.id or held["board_id"] != board_id:
        raise DataError("not_found", "No such filter set.")
    return held


def change_filters(conn, actor: Actor, board_id: str, set_id: str, name: str | None, filters: dict | None,
                   version: int) -> dict:
    held = _own_set(conn, actor, board_id, set_id)
    check_version(held, version, _set)
    name = a_title(name, "Give the set a name.", "name") if name is not None else held["name"]
    after = row(conn, """UPDATE di.boards_filter_sets SET name=:n, filters=CAST(:f AS jsonb), version=version+1,
                         updated_at=now() WHERE id=:id RETURNING *""", id=set_id, n=name,
                f=json.dumps(_clean(filters) if filters is not None else held["filters"]))
    audit.record(conn, "filter_set.updated", "filter_set", set_id, before=held, after=after)
    return _set(after)


def remove_filters(conn, actor: Actor, board_id: str, set_id: str, version: int) -> dict:
    _own_set(conn, actor, board_id, set_id)
    return lifecycle.soft_delete(conn, "filter_set", set_id, version, _set)


def restore_filters(conn, actor: Actor, board_id: str, set_id: str) -> dict:
    _own_set(conn, actor, board_id, set_id, deleted=True)
    return _set(lifecycle.restore(conn, "filter_set", set_id))
