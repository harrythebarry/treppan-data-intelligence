"""Reading and keeping boards: which ones a person may open, the whole board as the app shows it, and the write that
every change goes through (`changing`): lock, check, change, next version, layout kept.
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from contextlib import contextmanager

from sqlalchemy import text

from app.platform import audit, lifecycle
from app.platform.actor import Actor, current_actor
from app.platform.errors import DataError
from app.platform.http import check_version

from . import places, tiles

lifecycle.register("board", "di.boards_boards", name_column="title")
lifecycle.register("page", "di.boards_pages", name_column="name")
lifecycle.register("widget_ref", "di.boards_tiles", name_column="name")
lifecycle.register("filter_set", "di.boards_filter_sets", name_column="name")
lifecycle.register("board_subscription", "di.boards_subscriptions")
lifecycle.register("board_template", "di.boards_templates", name_column="title")

LIVE = "deleted_at IS NULL AND unpublished_at IS NULL"


def rows(conn, sql: str, **params) -> list[dict]:
    return [dict(r) for r in conn.execute(text(sql), params).mappings()]


def row(conn, sql: str, **params) -> dict | None:
    found = conn.execute(text(sql), params).mappings().first()
    return dict(found) if found else None


# -- who may open what -----------------------------------------------------------------------
def may_open(actor: Actor, board: dict) -> bool:
    if board["owner"] == actor.id:
        return True
    return board["scope"] != "mine" and places.belongs(actor.positions, board["scope"], board["scope_ref"])


def visible_rows(conn, actor: Actor) -> list[dict]:
    """The person's own boards and the copies published where they belong, newest change first."""
    held = places.places_of(actor.positions)
    found = rows(conn, f"""SELECT * FROM di.boards_boards WHERE {LIVE} AND (owner=:me OR scope<>'mine')
                           ORDER BY is_default DESC, updated_at DESC, id""", me=actor.id)
    return [b for b in found if b["owner"] == actor.id or (b["scope"], b["scope_ref"] or "") in held]


def find(conn, actor: Actor, board_id: str, for_update: bool = False) -> dict:
    """A board the person may open, else not_found (its existence is not told)."""
    found = row(conn, f"SELECT * FROM di.boards_boards WHERE id=:id AND {LIVE}"
                + (" FOR UPDATE" if for_update else ""), id=board_id)
    if found is None or not may_open(actor, found):
        raise DataError("not_found", "No such board.")
    return found


def ensure_editor(actor: Actor, board: dict) -> None:
    if board["owner"] != actor.id:
        raise DataError("not_owner", f"Only its owner can change “{board['title']}”. "
                                     "Administrators transfer it instead.")
    if board["published_from"]:
        raise DataError("invalid", "This is a published copy. Change the original, then update the copy.")


# -- the board as the app shows it ------------------------------------------------------------
def layout(conn, board_ids: Iterable[str]) -> dict[str, list[dict]]:
    """Live pages with their live tiles, by board, in order."""
    ids = list(board_ids)
    pages = rows(conn, """SELECT * FROM di.boards_pages WHERE board_id = ANY(:ids) AND deleted_at IS NULL
                          ORDER BY position, created_at, id""", ids=ids)
    placed = rows(conn, """SELECT * FROM di.boards_tiles WHERE board_id = ANY(:ids) AND deleted_at IS NULL
                           ORDER BY position, created_at, id""", ids=ids)
    on_page: dict[str, list[dict]] = {}
    for t in placed:
        on_page.setdefault(t["page_id"], []).append(t)
    out: dict[str, list[dict]] = {i: [] for i in ids}
    for p in pages:
        out[p["board_id"]].append(dict(p, tiles=on_page.get(p["id"], [])))
    return out


def present_page(page: dict) -> dict:
    return {"id": page["id"], "name": page["name"], "filters": page["filters"] or {}, "widgets": [
        {"id": t["id"], "widget": t["widget"], "position": i, "size": t["size"],
         "title": t["name"],
         **({"ownFilters": t["own_filters"]} if t["own_filters"] else {})}
        for i, t in enumerate(page["tiles"])]}


def present_many(conn, actor: Actor, boards: list[dict]) -> list[dict]:
    if not boards:
        return []
    ids = [b["id"] for b in boards]
    pages = layout(conn, ids)
    follows = {r["board_id"]: r for r in rows(conn, """SELECT board_id, count(*) AS n, bool_or(person=:me) AS me
        FROM di.boards_follows WHERE board_id = ANY(:ids) GROUP BY board_id""", ids=ids, me=actor.id)}
    sources = {r["id"]: r["version"] for r in rows(
        conn, "SELECT id, version FROM di.boards_boards WHERE id = ANY(:ids)",
        ids=[b["published_from"] for b in boards if b["published_from"]])}
    signed = [t["widget"] for b in boards if b["certified_by"] for p in pages[b["id"]] for t in p["tiles"]]
    broken = set(tiles.uncertified(signed)) if signed else set()
    out = []
    for b in boards:
        mine, own = pages[b["id"]], b["owner"] == actor.id
        certified = bool(b["certified_by"]) and not any(t["widget"] in broken for p in mine for t in p["tiles"])
        default = next((i for i, p in enumerate(mine) if p["id"] == b["default_page"]), 0)
        follow = follows.get(b["id"], {})
        shown = {**lifecycle.lifecycle_of(b), "id": b["id"], "title": b["title"], "owner": b["owner"],
                 "scope": b["scope"], "certified": certified, "defaultPage": default,
                 "pages": [present_page(p) for p in mine], "followers": follow.get("n", 0),
                 "following": bool(follow.get("me")), "locked": not own or bool(b["published_from"])}
        if b["description"]:
            shown["description"] = b["description"]
        if certified:
            shown["certifiedBy"] = b["certified_by"]
        if b["scope"] != "mine":
            shown["place"] = places.name_of(b["scope"], b["scope_ref"])
            shown["isDefault"] = b["is_default"]
            shown["publishedAt"] = b["published_at"]
            if b["scope_ref"]:
                shown["scopeRef"] = b["scope_ref"]
            if own:             # only the owner is told of the original, which only they can open
                shown["publishedFrom"] = b["published_from"]
                shown["behind"] = sources.get(b["published_from"]) != b["published_version"]
        out.append(shown)
    return out


def present(conn, actor: Actor, board: dict) -> dict:
    return present_many(conn, actor, [board])[0]


def shown(conn, actor: Actor, board_id: str) -> dict:
    return present(conn, actor, row(conn, "SELECT * FROM di.boards_boards WHERE id=:id", id=board_id))


# -- the one way a board changes ---------------------------------------------------------------
def snapshot(pages: list[dict]) -> list[dict]:
    return [{"id": p["id"], "name": p["name"], "position": p["position"], "filters": p["filters"] or {},
             "tiles": [{k: t[k] for k in ("id", "widget", "name", "size", "position", "own_filters")}
                       for t in p["tiles"]]} for p in pages]


def keep_layout(conn, board_id: str, version: int, action: str) -> None:
    conn.execute(text("""INSERT INTO di.boards_versions(board_id, version, action, layout, made_by)
                         VALUES(:b, :v, :a, CAST(:l AS jsonb), :by)
                         ON CONFLICT (board_id, version) DO NOTHING"""),
                 {"b": board_id, "v": version, "a": action, "by": current_actor().id,
                  "l": json.dumps(snapshot(layout(conn, [board_id])[board_id]))})


@contextmanager
def changing(conn, actor: Actor, board_id: str, version: int | None, action: str):
    """The owner changes a board: yields its row, locked and at the version they read. After the block the board has
    its next version and that layout is kept."""
    board = find(conn, actor, board_id, for_update=True)
    ensure_editor(actor, board)
    if version is not None:
        check_version(board, version, lambda b: present(conn, actor, b))
    yield board
    touch(conn, board_id, action)


def touch(conn, board_id: str, action: str) -> None:
    version = conn.execute(text("""UPDATE di.boards_boards SET version=version+1, updated_at=now()
                                   WHERE id=:id RETURNING version"""), {"id": board_id}).scalar_one()
    keep_layout(conn, board_id, version, action)


def live_page(conn, board_id: str, page_id: str) -> dict:
    found = row(conn, "SELECT * FROM di.boards_pages WHERE id=:p AND board_id=:b AND deleted_at IS NULL",
                p=page_id, b=board_id)
    if found is None:
        raise DataError("not_found", "No such page.")
    return found


def live_tile(conn, page_id: str, tile_id: str) -> dict:
    found = row(conn, "SELECT * FROM di.boards_tiles WHERE id=:t AND page_id=:p AND deleted_at IS NULL",
                t=tile_id, p=page_id)
    if found is None:
        raise DataError("not_found", "No such tile.")
    return found


def add_page(conn, actor: Actor, board_id: str, name: str, filters: dict | None = None,
             id_: str | None = None) -> str:
    return conn.execute(text(
        """INSERT INTO di.boards_pages(id, board_id, name, position, filters, created_by)
           VALUES(COALESCE(:id, di.boards_id('pg')), :b, :n,
                  (SELECT COALESCE(max(position)+1, 0) FROM di.boards_pages WHERE board_id=:b),
                  CAST(:f AS jsonb), :by) RETURNING id"""),
        {"id": id_, "b": board_id, "n": name, "f": json.dumps(filters or {}), "by": actor.id}).scalar_one()


def add_tile(conn, actor: Actor, board_id: str, page_id: str, widget: str, size: str, name: str,
             own_filters: dict | None = None, id_: str | None = None) -> str:
    return conn.execute(text(
        """INSERT INTO di.boards_tiles(id, board_id, page_id, widget, name, size, position, own_filters, created_by)
           VALUES(COALESCE(:id, di.boards_id('tl')), :b, :p, :w, :n, :s,
                  (SELECT COALESCE(max(position)+1, 0) FROM di.boards_tiles WHERE page_id=:p),
                  CAST(:f AS jsonb), :by) RETURNING id"""),
        {"id": id_, "b": board_id, "p": page_id, "w": widget, "n": name[:120], "s": size,
         "f": json.dumps(own_filters) if own_filters else None, "by": actor.id}).scalar_one()


def swap(conn, table: str, siblings: list[dict], row_id: str, delta: int) -> tuple[int, int]:
    """Move one step among its live siblings by exchanging places, so a deleted one keeps its own."""
    i = next((n for n, r in enumerate(siblings) if r["id"] == row_id), None)
    if i is None:
        raise DataError("not_found")
    j = i + delta
    if delta not in (-1, 1) or not 0 <= j < len(siblings):
        raise DataError("invalid", "It cannot move further that way.")
    places_held = [r["position"] for r in siblings]
    if len(set(places_held)) < len(places_held):        # two share a place after a restore: number them afresh
        for n, r in enumerate(siblings):
            r["position"] = n
            conn.execute(text(f"UPDATE {table} SET position=:p WHERE id=:id"), {"p": n, "id": r["id"]})
    for a, b in ((siblings[i], siblings[j]), (siblings[j], siblings[i])):
        conn.execute(text(f"UPDATE {table} SET position=:p, updated_at=now() WHERE id=:id"),
                     {"p": b["position"], "id": a["id"]})
    return i, j


def keep_certified(conn, board: dict, placed: list[str]) -> None:
    """Certification holds only while every tile is certified: another tile ends it, and the audit says so."""
    if not board["certified_by"] or not placed:
        return
    broken = tiles.uncertified(placed)
    if broken:
        end_certification(conn, board, broken, "A tile that is not a certified KPI was placed")


def end_certification(conn, board: dict, broken: list[str], why: str) -> None:
    conn.execute(text("UPDATE di.boards_boards SET certified_by=NULL, certified_at=NULL WHERE id=:id"),
                 {"id": board["id"]})
    audit.record(conn, "board.uncertified", "board", board["id"], before={"certifiedBy": board["certified_by"]},
                 after={"tiles": broken}, reason=why)
