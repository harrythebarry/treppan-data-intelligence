"""Databoards: a board holds which tiles to draw, never a figure. The figures behind a row, a file, and what a design job
drew are the places one could come from; each is called as a person with no level."""

from __future__ import annotations

from sqlalchemy import text

from app.db import json_param

D = "/api/data/v1"
B = D + "/boards/{board_id}"
P = B + "/pages/{page_id}"
LAYOUT = "answers the board: titles, page names and widget ids, guarded against figures when written"
OWN = "names, filters and times of the person's own"
ROUTES = {
    ("GET", D + "/boards"): {},
    ("GET", D + "/boards/deleted"): {},
    ("GET", D + "/boards/places"): {},
    ("GET", D + "/boards/others"): {},
    ("GET", D + "/boards/designs/{job_id}"): {"path": {"job_id": ""}},
    ("GET", D + "/boards/exports/{job_id}"): {"path": {"job_id": ""}},
    ("POST", D + "/boards"): {"json": {"title": "Mine", "widgets": ["w-free-cash"]}},
    ("POST", D + "/boards:from-template"): {"json": {"template": "board_pack"}, "refused": True},
    ("POST", D + "/boards:from-sentence"): {"json": {"sentence": "free cash"}},
    ("GET", B): {},
    ("PATCH", B): LAYOUT, ("DELETE", B): "what was deleted and until when it can be restored",
    ("POST", B + ":restore"): LAYOUT,
    ("POST", B + ":duplicate"): {},
    ("POST", B + ":transfer"): LAYOUT,
    ("POST", B + ":follow"): {}, ("POST", B + ":unfollow"): {},
    ("POST", B + ":certify"): LAYOUT, ("POST", B + ":uncertify"): LAYOUT,
    ("POST", B + ":shape"): {"json": {"page": "", "text": "add cash"}, "refused": True},
    ("POST", B + ":apply"): LAYOUT,
    ("POST", B + ":template"): {"json": {"title": "Ours"}},
    ("POST", B + ":export"): {"json": {"page": "pg-mine", "format": "xlsx"}, "refused": True},
    ("POST", B + "/pages"): LAYOUT, ("PATCH", P): LAYOUT, ("DELETE", P): "what was deleted",
    ("POST", P + ":move"): LAYOUT, ("POST", P + ":restore"): LAYOUT,
    ("POST", P + "/widgets"): {"json": {"widget": "w-ar-open"}},
    ("PATCH", P + "/widgets/{tile_id}"): LAYOUT, ("DELETE", P + "/widgets/{tile_id}"): "what was deleted",
    ("POST", B + "/widgets/{tile_id}:restore"): LAYOUT,
    ("GET", B + "/audience"): {"params": {"scope": "group"}},
    ("GET", B + "/copies"): {},
    ("POST", B + ":publish"): LAYOUT, ("POST", B + ":unpublish"): "the copy's id", ("POST", B + ":default"): LAYOUT,
    ("GET", B + "/versions"): {},
    ("POST", B + ":restore-version"): LAYOUT,
    ("GET", B + "/filter-sets"): {},
    ("POST", B + "/filter-sets"): {"json": {"name": "Mine", "filters": {"company": "Development"}}},
    ("PATCH", B + "/filter-sets/{set_id}"): OWN, ("DELETE", B + "/filter-sets/{set_id}"): OWN,
    ("POST", B + "/filter-sets/{set_id}:restore"): OWN,
    ("GET", D + "/board-subscriptions"): {},
    ("PUT", B + "/subscription"): {"json": {"cadence": "daily"}},
    ("PUT", D + "/weekly-brief/subscription"): {"json": {}},
    ("DELETE", D + "/board-subscriptions/{subscription_id}"): OWN,
    ("POST", D + "/board-subscriptions/{subscription_id}:restore"): OWN,
    ("GET", D + "/templates"): {},
    ("DELETE", D + "/templates/{template_id}"): OWN, ("POST", D + "/templates/{template_id}:restore"): OWN,
    ("GET", D + "/widgets/{widget_id}/rows/{row:path}/transactions"): {
        "path": {"widget_id": ""}, "refused": True},
    ("GET", D + "/work-tiles"): {},
    ("GET", D + "/work-tiles/{widget_id}/data"): {"path": {"widget_id": "wk-project-prj-trt"}, "refused": True},
}
DESIGN, EXPORT = "0000000d-0000-4000-8000-00000000000a", "0000000d-0000-4000-8000-00000000000b"
ROUTES[("GET", D + "/boards/designs/{job_id}")]["path"]["job_id"] = DESIGN
ROUTES[("GET", D + "/boards/exports/{job_id}")]["path"]["job_id"] = EXPORT
ROUTES[("GET", D + "/widgets/{widget_id}/rows/{row:path}/transactions")]["path"]["widget_id"] = \
    "w-receivables-collections-by-project"
ROUTES[("POST", B + ":shape")]["json"]["page"] = "pg-none"


def store(conn, owner, planted, publication_id) -> dict:
    """A board of theirs with a history, and a design job and an export job whose stored results hold the figure."""
    def put(sql, **values):
        conn.execute(text(sql), {"me": owner, "p": publication_id, **values})

    put("INSERT INTO di.boards_boards(id, title, owner, default_page, created_by) "
        "VALUES('brd-mine', 'Mine', :me, 'pg-mine', :me)")
    put("INSERT INTO di.boards_pages(id, board_id, name, position, created_by) "
        "VALUES('pg-mine', 'brd-mine', 'Overview', 0, :me)")
    put("""INSERT INTO di.boards_tiles(id, board_id, page_id, widget, name, size, position, created_by)
           VALUES('tl-mine', 'brd-mine', 'pg-mine', 'w-free-cash', 'Free cash', 'kpi', 0, :me)""")
    put("INSERT INTO di.boards_versions(board_id, version, action, layout, made_by) "
        "VALUES('brd-mine', 1, 'board.created', '[]', :me)")
    result = json_param({"status": "succeeded", "board": "brd-mine", "notes": [], "rendered": {"value": planted},
                         "sha256": planted})
    for id_, kind, payload in ((DESIGN, "board_design", {"kind": "sentence"}),
                               (EXPORT, "export", {"board_id": "brd-mine", "export_id": EXPORT})):
        put("""INSERT INTO ops.jobs(id, user_id, kind, publication_id, payload, status, result)
               VALUES(:id, :me, :kind, :p, CAST(:payload AS jsonb), 'succeeded', CAST(:r AS jsonb))""",
            id=id_, kind=kind, payload=json_param(payload), r=result)
    return {"board_id": "brd-mine", "page_id": "pg-mine", "tile_id": "tl-mine"}
