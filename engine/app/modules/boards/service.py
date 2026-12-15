"""Databoards: boards, pages and tiles. Other modules call these functions (harness/memory/boards-api.md).

Every change takes the caller's connection, checks that the person owns the board and has its present version, is
audited, and answers the whole board as that person sees it. Only the owner edits. A published copy is read with the
reader's own access: a board holds no figure, only which tiles to draw.
"""

from __future__ import annotations

import json

from sqlalchemy import text

from app.db import engine
from app.modules.figures import service as figures
from app.modules.figures.domains import opens_measures
from app.modules.home import service as home
from app.platform import audit, lifecycle, outbox
from app.platform.actor import Actor
from app.platform.errors import DataError
from app.platform.people import actor_for_person

from . import store, tiles
from .store import add_page, add_tile, changing, find, live_page, live_tile, row, rows, shown

MOST_PAGES = 20
MOST_TILES = 60


def a_title(words: str | None, what: str = "A board needs a title.", field: str = "title") -> str:
    words = (words or "").strip()
    if not words:
        raise DataError("invalid", what)
    outbox.guard_words(words, field=field)
    return words


def a_description(words: str | None) -> str | None:
    words = (words or "").strip() or None
    outbox.guard_words(words, field="description")
    return words


# -- the nine finance views, as boards ---------------------------------------------------------
def view_boards(actor: Actor, conn) -> list[dict]:
    """The finance views this person sees something on. They open the finance screens, and are certified only when
    every tile is (as any board is)."""
    found = []
    definitions = tiles.library()
    follows = {r["board_id"]: r for r in rows(conn, """SELECT board_id, count(*) AS n, bool_or(person=:me) AS me
        FROM di.boards_follows WHERE board_id LIKE 'view-%' GROUP BY board_id""", me=actor.id)}
    broken = None
    for view in tiles.finance_views():
        mine = [definitions[w] for w in view["widgets"]]
        if not any(opens_measures(actor, figures.widget_measures(w)) for w in mine):
            continue
        if broken is None:
            broken = set(tiles.uncertified([w for v in tiles.finance_views() for w in v["widgets"]]))
        id_ = tiles.VIEW_PREFIX + view["id"].replace("_", "-")
        follow = follows.get(id_, {})
        found.append({
            "id": id_, "title": view["title"], "description": view["description"], "owner": tiles.VIEW_OWNER,
            "createdBy": tiles.VIEW_OWNER, "createdAt": "2026-01-01T00:00:00Z", "updatedAt": "2026-01-01T00:00:00Z",
            "version": 1, "scope": "group", "place": "Finance", "locked": True, "standard": True,
            "opens": f"/data/finance/{view['id']}",
            "certified": bool(mine) and not any(w["id"] in broken for w in mine), "defaultPage": 0,
            "followers": follow.get("n", 0), "following": bool(follow.get("me")),
            "pages": [{"id": f"{id_}-page", "name": "Overview", "filters": {}, "widgets": [
                {"id": f"{id_}-{w['id']}", "widget": w["id"], "position": i, "size": tiles.size_of(w["id"], w)}
                for i, w in enumerate(mine)]}]})
    return found


def view_board(actor: Actor, conn, board_id: str) -> dict:
    found = next((b for b in view_boards(actor, conn) if b["id"] == board_id), None)
    if found is None:
        raise DataError("not_found", "No such board.")
    return found


def is_view(board_id: str) -> bool:
    return board_id.startswith(tiles.VIEW_PREFIX)


def refuse_view(board_id: str) -> None:
    if is_view(board_id):
        raise DataError("not_owner", "This is a finance view. Duplicate it to change it.")


# -- reading -----------------------------------------------------------------------------------
def boards(actor: Actor) -> list[dict]:
    """Every board the person may open: theirs, those published where they belong, and the finance views."""
    with engine().connect() as conn:
        mine = store.present_many(conn, actor, store.visible_rows(conn, actor))
        return [*mine, *view_boards(actor, conn)]


def board(actor: Actor, board_id: str, conn=None) -> dict:
    if conn is None:
        with engine().connect() as c:
            return board(actor, board_id, c)
    if is_view(board_id):
        return view_board(actor, conn, board_id)
    return store.present(conn, actor, find(conn, actor, board_id))


def others(actor: Actor) -> list[dict]:
    """For an administrator handing boards over: whose board it is, its name and version. Never its tiles."""
    with engine().connect() as conn:
        return [{"id": b["id"], "title": b["title"], "owner": b["owner"], "version": b["version"],
                 "updatedAt": b["updated_at"]} for b in rows(
            conn, """SELECT id, title, owner, version, updated_at FROM di.boards_boards
                     WHERE deleted_at IS NULL AND published_from IS NULL AND owner<>:me ORDER BY owner, title, id""",
            me=actor.id)]


def deleted(actor: Actor) -> list[dict]:
    """What this person deleted in Databoards and can still restore."""
    with engine().connect() as conn:
        found = rows(conn, """
            SELECT 'board' AS type, b.id, b.title AS name, b.deleted_by, b.deleted_at, NULL AS parent
              FROM di.boards_boards b WHERE b.deleted_at IS NOT NULL AND b.published_from IS NULL
            UNION ALL
            SELECT 'page', p.id, p.name || ' (' || b.title || ')', p.deleted_by, p.deleted_at, b.id
              FROM di.boards_pages p JOIN di.boards_boards b ON b.id=p.board_id AND b.owner=:me AND b.deleted_at IS NULL
             WHERE p.deleted_at IS NOT NULL AND b.published_from IS NULL
            UNION ALL
            SELECT 'widget_ref', t.id, t.name || ' on ' || b.title, t.deleted_by, t.deleted_at, b.id
              FROM di.boards_tiles t JOIN di.boards_boards b ON b.id=t.board_id AND b.owner=:me AND b.deleted_at IS NULL
              JOIN di.boards_pages p ON p.id=t.page_id AND p.deleted_at IS NULL
             WHERE t.deleted_at IS NOT NULL AND b.published_from IS NULL
            ORDER BY deleted_at DESC""", me=actor.id)
    return [{"type": r["type"], "id": r["id"], "name": r["name"], "deletedBy": r["deleted_by"],
             "deletedAt": r["deleted_at"], "restoreUntil": r["deleted_at"] + lifecycle_window(),
             **({"parent": r["parent"]} if r["parent"] else {})}
            for r in found if r["deleted_by"] == actor.id]


def lifecycle_window():
    from datetime import timedelta

    return timedelta(days=lifecycle.RESTORE_DAYS)


# -- templates -----------------------------------------------------------------------------------
def templates(actor: Actor) -> list[dict]:
    """The library's templates, the shared ones people made, and the person's own."""
    with engine().connect() as conn:
        own = rows(conn, """SELECT * FROM di.boards_templates WHERE deleted_at IS NULL AND (shared OR created_by=:me)
                            ORDER BY created_at DESC, id""", me=actor.id)
    return [*({"id": t["id"], "title": t["title"], "question": t["question"], "widgets": t["widgets"],
               "madeBy": t["created_by"], "shared": t["shared"], "version": t["version"]} for t in own),
            *tiles.templates()]


def template(actor: Actor, template_id: str) -> dict:
    found = next((t for t in templates(actor) if t["id"] == template_id), None)
    if found is None:
        raise DataError("not_found", "No such template.")
    return found


def make_template(conn, actor: Actor, board_id: str, title: str, question: str | None, shared: bool) -> dict:
    from . import places

    source = board(actor, board_id, conn)
    title = a_title(title, "A template needs a title.")
    question = a_description(question) or ""
    if shared and not places.may_publish(actor, "group", None):
        raise DataError("forbidden", "Sharing a template with everybody needs the right to publish to the group.")
    widgets = list(dict.fromkeys(t["widget"] for p in source["pages"] for t in p["widgets"]
                                 if not t["widget"].startswith("w-tracked-")))
    if not widgets:
        raise DataError("invalid", "An empty board makes an empty template. Add a tile first.")
    made = row(conn, """INSERT INTO di.boards_templates(title, question, widgets, shared, created_by)
                        VALUES(:t, :q, CAST(:w AS jsonb), :s, :by) RETURNING *""",
               t=title, q=question, w=json.dumps(widgets), s=shared, by=actor.id)
    audit.record(conn, "board_template.created", "board_template", made["id"], after=made)
    return {"id": made["id"], "title": title, "question": question, "widgets": widgets, "madeBy": actor.id,
            "shared": shared, "version": 1}


def remove_template(conn, actor: Actor, template_id: str, version: int) -> dict:
    held = lifecycle.fetch(conn, "board_template", template_id)
    if held is None or not (held["shared"] or held["created_by"] == actor.id):
        raise DataError("not_found", "No such template.")
    if held["created_by"] != actor.id:
        raise DataError("not_owner", "Only the person who made a template can delete it.")
    return lifecycle.soft_delete(conn, "board_template", template_id, version)


def restore_template(conn, actor: Actor, template_id: str) -> dict:
    held = lifecycle.fetch(conn, "board_template", template_id, include_deleted=True)
    if held is None or held["created_by"] != actor.id:
        raise DataError("not_found", "No such template.")
    made = lifecycle.restore(conn, "board_template", template_id)
    return {"id": made["id"], "title": made["title"], "question": made["question"], "widgets": made["widgets"],
            "madeBy": actor.id, "shared": made["shared"], "version": made["version"]}


# -- making a board ------------------------------------------------------------------------------
def create(conn, actor: Actor, title: str, widgets: list[str] = (), description: str | None = None,
           trusted: bool = False) -> dict:
    """A new board of the person's own with one page. `trusted`: the widgets come from a template or a design job
    this person already opened."""
    board_id = _new_board(conn, actor, title, description)
    page = add_page(conn, actor, board_id, "Overview")
    _set_default(conn, board_id, page)
    _place(conn, actor, board_id, page, widgets, trusted)
    store.keep_layout(conn, board_id, 1, "board.created")
    return shown(conn, actor, board_id)


def _new_board(conn, actor: Actor, title: str, description: str | None) -> str:
    title, description = a_title(title), a_description(description)
    made = row(conn, """INSERT INTO di.boards_boards(title, description, owner, created_by)
                        VALUES(:t, :d, :me, :me) RETURNING *""", t=title, d=description, me=actor.id)
    audit.record(conn, "board.created", "board", made["id"], after=made)
    return made["id"]


def _set_default(conn, board_id: str, page_id: str) -> None:
    conn.execute(text("UPDATE di.boards_boards SET default_page=:p WHERE id=:b"), {"p": page_id, "b": board_id})


def _place(conn, actor: Actor, board_id: str, page_id: str, widgets, trusted: bool = False) -> None:
    widgets = list(widgets)
    if len(widgets) > MOST_TILES:
        raise DataError("invalid", "That is too many tiles for one page.")
    known = tiles.definitions(widgets)
    for w in widgets:
        size = tiles.size_of(w, known.get(w)) if trusted else tiles.openable(actor, w)
        add_tile(conn, actor, board_id, page_id, w, size, tiles.title_of(w, known.get(w)))


def create_from_template(conn, actor: Actor, template_id: str, title: str | None) -> dict:
    t = template(actor, template_id)
    return create(conn, actor, title if title is not None else t["title"], t["widgets"], t["question"], trusted=True)


def duplicate(conn, actor: Actor, board_id: str) -> dict:
    """The person's own copy: new page and tile ids, not certified, shared with nobody."""
    source = board(actor, board_id, conn)
    made = _new_board(conn, actor, f"Copy of {source['title']}"[:120], source.get("description"))
    known = tiles.definitions([t["widget"] for p in source["pages"] for t in p["widgets"]])
    for i, p in enumerate(source["pages"]):
        page = add_page(conn, actor, made, p["name"], p["filters"])
        if i == source["defaultPage"]:
            _set_default(conn, made, page)
        for t in p["widgets"]:
            if t["widget"].startswith("w-tracked-") and source["owner"] != actor.id:
                continue        # a figure of somebody else's task
            add_tile(conn, actor, made, page, t["widget"], t["size"],
                     tiles.title_of(t["widget"], known.get(t["widget"])), t.get("ownFilters"))
    store.keep_layout(conn, made, 1, "board.created")
    return shown(conn, actor, made)


# -- the board itself ---------------------------------------------------------------------------
def update(conn, actor: Actor, board_id: str, patch: dict, version: int) -> dict:
    refuse_view(board_id)
    with changing(conn, actor, board_id, version, "board.updated") as b:
        pages = store.layout(conn, [board_id])[board_id]
        values = {}
        if patch.get("title") is not None:
            values["title"] = a_title(patch["title"])
        if patch.get("description") is not None:
            values["description"] = a_description(patch["description"])
        if patch.get("defaultPage") is not None:
            if not 0 <= patch["defaultPage"] < len(pages):
                raise DataError("invalid", "There is no such page.")
            values["default_page"] = pages[patch["defaultPage"]]["id"]
        if values:
            conn.execute(text("UPDATE di.boards_boards SET " + ", ".join(f"{k}=:{k}" for k in values)
                              + " WHERE id=:id"), {**values, "id": board_id})
        renamed = "title" in values and values["title"] != b["title"]
        audit.record(conn, "board.renamed" if renamed else "board.updated", "board", board_id,
                     before={k: b[k] for k in values}, after=values)
    return shown(conn, actor, board_id)


def remove(conn, actor: Actor, board_id: str, version: int) -> dict:
    refuse_view(board_id)
    b = find(conn, actor, board_id, for_update=True)
    if b["published_from"]:
        raise DataError("invalid", "This is a published copy. Unpublish it instead.")
    if store.present(conn, actor, b)["certified"] and (b["owner"] != actor.id or b["certified_by"] != actor.id):
        raise DataError("not_owner", f"“{b['title']}” is certified: only its certifying owner can delete it.")
    if b["owner"] != actor.id:
        raise DataError("not_owner", f"Only its owner can delete “{b['title']}”.")
    if row(conn, "SELECT id FROM di.boards_boards WHERE published_from=:id AND unpublished_at IS NULL AND "
                 "deleted_at IS NULL LIMIT 1", id=board_id):
        # The version first: a stale caller gets the board as it is.
        store.check_version(b, version, lambda x: store.present(conn, actor, x))
        raise DataError("invalid", "Unpublish its published copies first.")
    return lifecycle.soft_delete(conn, "board", board_id, version, lambda x: store.present(conn, actor, x))


def restore(conn, actor: Actor, board_id: str) -> dict:
    held = lifecycle.fetch(conn, "board", board_id, include_deleted=True, for_update=True)
    mine = held is not None and actor.id in (held["owner"], held["deleted_by"])
    if held is None or held["deleted_at"] is None or not (mine or actor.has("admin")):
        raise DataError("not_found", "It is not in Recently deleted.")
    if held["deleted_by"] != actor.id and not actor.has("admin"):
        raise DataError("forbidden", "Only the person who deleted it, or a data administrator, can restore it.")
    back = lifecycle.restore(conn, "board", board_id)
    store.keep_layout(conn, board_id, back["version"], "board.restored")
    return shown(conn, actor, board_id)


def transfer(conn, actor: Actor, board_id: str, to: str, version: int) -> dict:
    """By its owner, or by an administrator when somebody leaves; never by an administrator to themselves. Published
    copies follow their original. Certification stays, and so does who gave it."""
    refuse_view(board_id)
    b = row(conn, f"SELECT * FROM di.boards_boards WHERE id=:id AND {store.LIVE} FOR UPDATE", id=board_id)
    admin = actor.has("admin")
    if b is None or not (admin or store.may_open(actor, b)):
        raise DataError("not_found", "No such board.")
    if b["owner"] != actor.id and not admin:
        raise DataError("not_owner", f"Only its owner or a data administrator can transfer “{b['title']}”.")
    if b["published_from"]:
        raise DataError("invalid", "This is a published copy. Transfer the original.")
    store.check_version(b, version, lambda x: store.present(conn, actor, x))
    if to == b["owner"]:
        raise DataError("invalid", "They already own it. Choose someone else.")
    if to == actor.id:
        raise DataError("forbidden", "An administrator transfers a board to someone else, not to themselves.")
    if to.startswith(("system:", "service:")) or not actor_for_person(to).has("boards"):
        raise DataError("invalid", "Choose a person who has Databoards to transfer it to.")
    conn.execute(text("UPDATE di.boards_boards SET owner=:to WHERE id=:id OR published_from=:id"),
                 {"to": to, "id": board_id})
    audit.record(conn, "board.transferred", "board", board_id, before={"owner": b["owner"]}, after={"owner": to})
    store.touch(conn, board_id, "board.transferred")
    _keep_copies_current(conn, board_id, b["version"])
    outbox.emit(conn, "board.transferred", [to], "board", board_id, f"You now own the board “{b['title']}”.",
                link=f"/data/boards/{board_id}")
    return shown(conn, actor, board_id)


def _keep_copies_current(conn, board_id: str, was: int) -> None:
    """A change that leaves the layout as it was does not make a copy fall behind."""
    conn.execute(text("""UPDATE di.boards_boards c SET published_version=s.version FROM di.boards_boards s
                         WHERE s.id=:id AND c.published_from=s.id AND c.published_version=:was"""),
                 {"id": board_id, "was": was})


def set_follow(conn, actor: Actor, board_id: str, on: bool) -> dict:
    board(actor, board_id, conn)          # they may open it
    if on:
        changed = conn.execute(text("INSERT INTO di.boards_follows(board_id, person) VALUES(:b, :p) "
                                    "ON CONFLICT DO NOTHING"), {"b": board_id, "p": actor.id}).rowcount
    else:
        changed = conn.execute(text("DELETE FROM di.boards_follows WHERE board_id=:b AND person=:p"),
                               {"b": board_id, "p": actor.id}).rowcount
    if changed:
        audit.record(conn, "board.followed" if on else "board.unfollowed", "board", board_id)
    return board(actor, board_id, conn)


# -- pages ------------------------------------------------------------------------------------------
def create_page(conn, actor: Actor, board_id: str, name: str, version: int, template_id: str | None = None) -> dict:
    refuse_view(board_id)
    with changing(conn, actor, board_id, version, "page.created") as b:
        t = template(actor, template_id) if template_id else None
        count = len(store.layout(conn, [board_id])[board_id])
        if count >= MOST_PAGES:
            raise DataError("invalid", "That is as many pages as a board holds.")
        outbox.guard_words(name, field="page name")
        title = (name or "").strip() or (t["title"] if t else f"Page {count + 1}")
        page = add_page(conn, actor, board_id, title)
        if t:
            store.keep_certified(conn, b, t["widgets"])
            _place(conn, actor, board_id, page, t["widgets"], trusted=True)
        audit.record(conn, "page.created", "page", page, after={
            "board": board_id, "name": title, **({"template": t["id"]} if t else {})})
    return shown(conn, actor, board_id)


def update_page(conn, actor: Actor, board_id: str, page_id: str, patch: dict, version: int) -> dict:
    refuse_view(board_id)
    with changing(conn, actor, board_id, version, "page.updated"):
        p = live_page(conn, board_id, page_id)
        values = {"name": p["name"], "filters": p["filters"]}
        if patch.get("name") is not None:
            values["name"] = a_title(patch["name"], "A page needs a name.", "page name")
        if patch.get("filters") is not None:
            values["filters"] = {k: v for k, v in patch["filters"].items() if v}
        conn.execute(text("""UPDATE di.boards_pages SET name=:n, filters=CAST(:f AS jsonb), version=version+1,
                             updated_at=now() WHERE id=:id"""),
                     {"n": values["name"], "f": json.dumps(values["filters"]), "id": page_id})
        audit.record(conn, "page.updated", "page", page_id,
                     before={"name": p["name"], "filters": p["filters"]}, after=values)
    return shown(conn, actor, board_id)


def move_page(conn, actor: Actor, board_id: str, page_id: str, delta: int, version: int) -> dict:
    refuse_view(board_id)
    with changing(conn, actor, board_id, version, "page.moved"):
        i, j = store.swap(conn, "di.boards_pages", store.layout(conn, [board_id])[board_id], page_id, delta)
        audit.record(conn, "page.moved", "page", page_id, before=i, after=j)
    return shown(conn, actor, board_id)


def remove_page(conn, actor: Actor, board_id: str, page_id: str, version: int) -> dict:
    refuse_view(board_id)
    with changing(conn, actor, board_id, version, "page.deleted"):
        p = live_page(conn, board_id, page_id)
        if len(store.layout(conn, [board_id])[board_id]) <= 1:
            raise DataError("last_page", "A board keeps one page.")
        # The default page is kept by id: the first page stands in until this one is back.
        answer = lifecycle.soft_delete(conn, "page", page_id, p["version"])
    return answer


def restore_page(conn, actor: Actor, board_id: str, page_id: str) -> dict:
    refuse_view(board_id)
    with changing(conn, actor, board_id, None, "page.restored") as b:
        held = row(conn, "SELECT id FROM di.boards_pages WHERE id=:p AND board_id=:b AND deleted_at IS NOT NULL",
                   p=page_id, b=board_id)
        if held is None:
            raise DataError("not_found", "It is not in Recently deleted.")
        lifecycle.restore(conn, "page", page_id)
        store.keep_certified(conn, b, [r["widget"] for r in rows(
            conn, "SELECT widget FROM di.boards_tiles WHERE page_id=:p AND deleted_at IS NULL", p=page_id)])
    return shown(conn, actor, board_id)


# -- tiles -------------------------------------------------------------------------------------------
def add_widget(conn, actor: Actor, board_id: str, page_id: str | None, widget: str, size: str | None = None,
               own_filters: dict | None = None) -> dict:
    """Place a widget at the end of a page (the first page when none is named)."""
    refuse_view(board_id)
    with changing(conn, actor, board_id, None, "widget.added") as b:
        pages = store.layout(conn, [board_id])[board_id]
        page = next((p for p in pages if page_id in (None, p["id"])), None)
        if page is None:
            raise DataError("not_found", "No such page.")
        if len(page["tiles"]) >= MOST_TILES:
            raise DataError("invalid", "That is as many tiles as a page holds.")
        natural = tiles.openable(actor, widget)
        if size and (size == "kpi") != (natural == "kpi"):
            raise DataError("invalid", "A figure tile stays a figure tile.")
        store.keep_certified(conn, b, [widget])
        filters = {k: v for k, v in (own_filters or {}).items() if v}
        known = tiles.definitions([widget]).get(widget)
        tile = add_tile(conn, actor, board_id, page["id"], widget, size or natural, tiles.title_of(widget, known),
                        filters)
        audit.record(conn, "widget.added", "widget_ref", tile,
                     after={"board": board_id, "page": page["id"], "widget": widget, "ownFilters": filters or None})
    return shown(conn, actor, board_id)


def change_widget(conn, actor: Actor, board_id: str, page_id: str, tile_id: str, version: int,
                  move: int | None = None, size: str | None = None) -> dict:
    refuse_view(board_id)
    with changing(conn, actor, board_id, version, "widget.moved" if move else "widget.resized"):
        t = live_tile(conn, live_page(conn, board_id, page_id)["id"], tile_id)
        if move is not None:
            siblings = next(p for p in store.layout(conn, [board_id])[board_id] if p["id"] == page_id)["tiles"]
            i, j = store.swap(conn, "di.boards_tiles", siblings, tile_id, move)
            audit.record(conn, "widget.moved", "widget_ref", tile_id, before=i, after=j)
        if size is not None:
            if (size == "kpi") != (t["size"] == "kpi"):
                raise DataError("invalid", "A figure tile stays a figure tile.")
            conn.execute(text("UPDATE di.boards_tiles SET size=:s, updated_at=now() WHERE id=:id"),
                         {"s": size, "id": tile_id})
            audit.record(conn, "widget.resized", "widget_ref", tile_id, before=t["size"], after=size)
    return shown(conn, actor, board_id)


def remove_widget(conn, actor: Actor, board_id: str, page_id: str, tile_id: str, version: int) -> dict:
    refuse_view(board_id)
    with changing(conn, actor, board_id, version, "widget_ref.deleted"):
        t = live_tile(conn, live_page(conn, board_id, page_id)["id"], tile_id)
        answer = lifecycle.soft_delete(conn, "widget_ref", tile_id, t["version"])
    return answer


def restore_widget(conn, actor: Actor, board_id: str, tile_id: str) -> dict:
    refuse_view(board_id)
    with changing(conn, actor, board_id, None, "widget_ref.restored") as b:
        held = row(conn, "SELECT * FROM di.boards_tiles WHERE id=:t AND board_id=:b AND deleted_at IS NOT NULL",
                   t=tile_id, b=board_id)
        if held is None:
            raise DataError("not_found", "It is not in Recently deleted.")
        lifecycle.restore(conn, "widget_ref", tile_id)
        if not row(conn, "SELECT id FROM di.boards_pages WHERE id=:p AND deleted_at IS NULL", p=held["page_id"]):
            # Its page is gone: it comes back on the first page rather than out of sight.
            first = store.layout(conn, [board_id])[board_id][0]["id"]
            conn.execute(text("""UPDATE di.boards_tiles SET page_id=:p, position=(SELECT COALESCE(max(position)+1, 0)
                                 FROM di.boards_tiles WHERE page_id=:p) WHERE id=:t"""), {"p": first, "t": tile_id})
        store.keep_certified(conn, b, [held["widget"]])
    return shown(conn, actor, board_id)


def apply_changes(conn, actor: Actor, board_id: str, page_id: str, changes: list[dict], version: int) -> dict:
    """Apply what a shape preview offered: add, remove, or put one tile in another's place."""
    refuse_view(board_id)
    if not changes:
        raise DataError("invalid", "There is nothing to apply.")
    with changing(conn, actor, board_id, version, "board.shaped") as b:
        live_page(conn, board_id, page_id)
        placed = [c["widget"] for c in changes if c["kind"] != "remove"]
        sizes = {w: tiles.openable(actor, w) for w in placed}
        known = tiles.definitions(placed)
        store.keep_certified(conn, b, placed)
        said = []
        for c in changes:
            on = next(p for p in store.layout(conn, [board_id])[board_id] if p["id"] == page_id)["tiles"]
            widget = c["widget"]
            if c["kind"] == "remove":
                for t in on:
                    if t["widget"] == widget:
                        lifecycle.soft_delete(conn, "widget_ref", t["id"], t["version"])
            elif c["kind"] == "change" and (old := next((t for t in on if t["widget"] == c.get("replaces")), None)):
                conn.execute(text("""UPDATE di.boards_tiles SET widget=:w, name=:n, size=:s, version=version+1,
                                     updated_at=now() WHERE id=:id"""),
                             {"w": widget, "n": tiles.title_of(widget, known.get(widget)), "s": sizes[widget],
                              "id": old["id"]})
            elif not any(t["widget"] == widget for t in on):
                add_tile(conn, actor, board_id, page_id, widget, sizes[widget],
                         tiles.title_of(widget, known.get(widget)))
            said.append({"kind": c["kind"], "widget": widget, "replaces": c.get("replaces"),
                         "route": (known.get(widget) or {}).get("route")})
        audit.record(conn, "board.shaped", "board", board_id, after=said)
    return shown(conn, actor, board_id)


# -- certified boards ---------------------------------------------------------------------------------
def certify(conn, actor: Actor, board_id: str, version: int) -> dict:
    """The owner, who may certify figures, vouches for a board whose every tile is a certified KPI."""
    refuse_view(board_id)
    if not actor.has("certify"):
        raise DataError("forbidden", "Your role does not certify.")
    with changing(conn, actor, board_id, version, "board.certified"):
        placed = [t["widget"] for p in store.layout(conn, [board_id])[board_id] for t in p["tiles"]]
        if not placed:
            raise DataError("invalid", "An empty board cannot be certified.")
        broken = tiles.uncertified(placed)
        if broken:
            known = tiles.definitions(broken)
            names = ", ".join(tiles.title_of(w, known.get(w)) for w in broken[:4])
            more = " and others" if len(broken) > 4 else ""
            raise DataError("invalid", f"Every tile must be a certified KPI. These are not: {names}{more}.")
        conn.execute(text("UPDATE di.boards_boards SET certified_by=:by, certified_at=now() WHERE id=:id"),
                     {"by": actor.id, "id": board_id})
        audit.record(conn, "board.certified", "board", board_id, after={"tiles": placed})
    return shown(conn, actor, board_id)


def uncertify(conn, actor: Actor, board_id: str, version: int, reason: str | None) -> dict:
    """Ended by who gave it, or by somebody else who certifies figures. The owner alone cannot lift it to delete."""
    refuse_view(board_id)
    b = find(conn, actor, board_id, for_update=True)
    store.check_version(b, version, lambda x: store.present(conn, actor, x))
    if not b["certified_by"]:
        raise DataError("invalid", "It is not certified.")
    if actor.id != b["certified_by"] and not actor.has("certify"):
        raise DataError("forbidden", "Only who certified it, or someone who certifies figures, can end this.")
    original = b["published_from"] or board_id
    for one in rows(conn, """SELECT * FROM di.boards_boards WHERE (id=:id OR published_from=:id)
                             AND certified_by IS NOT NULL AND deleted_at IS NULL""", id=original):
        store.end_certification(conn, one, [], reason or "Ended by a person")
        was = one["version"]
        store.touch(conn, one["id"], "board.uncertified")
        if not one["published_from"]:
            _keep_copies_current(conn, one["id"], was)
    return shown(conn, actor, board_id)


def sweep_certification() -> int:
    """On the clock: end the certification of boards that hold a tile that is no longer certified."""
    with engine().begin() as conn:
        held = rows(conn, "SELECT * FROM di.boards_boards WHERE certified_by IS NOT NULL AND deleted_at IS NULL "
                          "FOR UPDATE SKIP LOCKED")
        pages = store.layout(conn, [b["id"] for b in held])
        broken = set(tiles.uncertified([t["widget"] for ps in pages.values() for p in ps for t in p["tiles"]])) \
            if held else set()
        ended = 0
        for b in held:
            mine = sorted({t["widget"] for p in pages[b["id"]] for t in p["tiles"]} & broken)
            if mine:
                store.end_certification(conn, b, mine, "A KPI on it is no longer certified")
                ended += 1
    return ended


# -- what a reader of a board may open ------------------------------------------------------------------
def made_widget(actor: Actor, widget_id: str) -> dict | None:
    """A tile made from a sentence opens for whoever made it and for whoever may open a board or a shared template
    that holds it."""
    with engine().connect() as conn:
        w = row(conn, "SELECT * FROM di.boards_widgets WHERE id=:id", id=widget_id)
        if w is None:
            return None
        if w["made_by"] != actor.id:
            held = rows(conn, f"""SELECT DISTINCT b.* FROM di.boards_boards b JOIN di.boards_tiles t ON t.board_id=b.id
                                  JOIN di.boards_pages p ON p.id=t.page_id AND p.deleted_at IS NULL
                                  WHERE t.widget=:w AND t.deleted_at IS NULL
                                    AND b.{store.LIVE.replace(' AND ', ' AND b.')}""", w=widget_id)
            if not any(store.may_open(actor, b) for b in held) and not row(
                    conn, """SELECT id FROM di.boards_templates WHERE deleted_at IS NULL AND shared
                             AND widgets ? :w""", w=widget_id):
                return None
    return dict(w["definition"])


# -- Home -------------------------------------------------------------------------------------------------
def home_module(actor: Actor) -> dict:
    mine = boards(actor) if actor.has("boards") else []
    own = [b for b in mine if not b.get("standard")]
    followed = next((b for b in mine if b["following"]), None)
    return {"count": len(own), "label": "boards" if own else "No boards yet", "headline": f"Following “{followed['title']}”" if followed
            else "Start from a template" if not own else f"Last changed: “{own[0]['title']}”"}


def followed_widgets(actor: Actor) -> list[str]:
    """The tiles of the boards they follow that they see, three of each board."""
    out = []
    for b in boards(actor) if actor.has("boards") else []:
        if not b["following"] or not b["pages"]:
            continue
        on = [t["widget"] for t in b["pages"][b["defaultPage"]]["widgets"] if not t["widget"].startswith("wk-")]
        known = tiles.definitions(on)
        out += [w for w in on if w in known and figures.widget_visible(actor, known[w])][:3]
    return list(dict.fromkeys(out))


def followers_of_kpis(kpis) -> list[str]:
    """People who follow a live board, or a finance view, with a tile that draws one of these KPIs. It says nothing
    of who may see the figure: the caller checks each person's access."""
    wanted = set(kpis)
    with engine().connect() as conn:
        placed = rows(conn, f"""SELECT DISTINCT b.id, b.owner, b.scope, b.scope_ref, t.widget FROM di.boards_boards b
            JOIN di.boards_pages p ON p.board_id=b.id AND p.deleted_at IS NULL
            JOIN di.boards_tiles t ON t.page_id=p.id AND t.deleted_at IS NULL
            WHERE b.{store.LIVE.replace(" AND ", " AND b.")}
              AND EXISTS (SELECT 1 FROM di.boards_follows f WHERE f.board_id=b.id)""")
        follows = rows(conn, "SELECT board_id, person FROM di.boards_follows ORDER BY at, person")
    known = tiles.definitions([t["widget"] for t in placed])
    draws = {i for i, w in known.items() if wanted & set(figures.widget_measures(w))}
    on = {t["id"] for t in placed if t["widget"] in draws}
    for view in tiles.finance_views():
        if any(wanted & set(figures.widget_measures(w)) for w in tiles.definitions(view["widgets"]).values()):
            on.add(tiles.VIEW_PREFIX + view["id"].replace("_", "-"))
    return list(dict.fromkeys(f["person"] for f in follows if f["board_id"] in on))


home.register_module("boards", home_module)
home.register_followed("boards", followed_widgets)
figures.register_widgets(tiles.MADE_PREFIX, made_widget)
figures.register_widgets(tiles.CUT_PREFIX, tiles.cut_tile)
