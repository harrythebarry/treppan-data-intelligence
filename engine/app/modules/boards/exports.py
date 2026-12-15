"""A page as a file: PDF or Excel, drawn once at export access and rendered by the worker.

It reuses the engine's dashboard export (app/api/export_routes.submit_dashboard_export), so a figure the person may
only view is drawn "Outside your export access", and the file names the businesses it covers. Its description says who
exported it and when. The file is fetched from GET /api/v1/exports/{id}/download with the person's own sign-in, and
their access is checked again there.
"""

from __future__ import annotations

from datetime import UTC, datetime

from app.api.export_routes import submit_dashboard_export
from app.dashboards import DashboardSpec, render
from app.db import engine
from app.errors import ServiceError
from app.modules.figures import service as figures
from app.platform import audit
from app.platform.actor import Actor
from app.platform.errors import DataError

from . import service, tiles

PER_SECTION = 8
MOST_SECTIONS = 8


def _element(w: dict) -> tuple[str, dict]:
    """The tile as the designer's specification has it; a list or a checklist is written out as a table."""
    kind, element = w["spec"]["kind"], tiles.whole_element(w)
    if kind == "tile":
        return "tiles", {**element, "label": (element.get("label") or w["title"])[:80]}
    if kind != "chart":
        element = {k: v for k, v in element.items() if k in ("measures", "group_by", "filters", "period")}
        element["kind"] = "table"
    return "charts", {**element, "id": w["id"][:60], "title": w["title"]}


def _spec(title: str, placed: list[dict], section: str) -> DashboardSpec:
    groups = {"tiles": [], "charts": []}
    for w in placed:
        place, element = _element(w)
        groups[place].append(element)
    sections = []
    for place in ("tiles", "charts"):
        for i in range(0, len(groups[place]), PER_SECTION):
            sections.append({"title": section, place: groups[place][i:i + PER_SECTION]})
    if len(sections) > MOST_SECTIONS:
        raise DataError("invalid", "This page holds more than one file takes. Split it into two pages first.")
    return DashboardSpec(title=title[:100], sections=sections)


def draw(actor: Actor, board: dict, page: dict, filters: dict) -> dict:
    """The page as one drawn dashboard. Called at export access by the submission."""
    pub = figures.active_load()
    known = tiles.definitions([t["widget"] for t in page["widgets"]])
    left_out = [tiles.title_of(t["widget"], None) for t in page["widgets"] if t["widget"] not in known]
    title = board["title"] if len(board["pages"]) == 1 else f"{board['title']}: {page['name']}"
    shared = [known[t["widget"]] for t in page["widgets"] if t["widget"] in known and not t.get("ownFilters")]
    notes, drawn = [], None
    cut, said = figures.page_from_filters(actor, pub, filters)
    notes += [n for n in said if n.startswith("Not ")]
    if shared:
        drawn = render(pub, _spec(title, shared, page["name"][:80]), cut)
    for t in page["widgets"]:
        if t["widget"] in known and t.get("ownFilters"):
            w = known[t["widget"]]
            own, _ = figures.page_from_filters(actor, pub, t["ownFilters"])
            # Named with its filters, because an Excel sheet has no section headings.
            places = ", ".join(str(v) for k, v in t["ownFilters"].items() if k in ("company", "project", "cross"))
            named = f"{w['title'][:50]} ({places})" if places else f"{w['title'][:50]} (its own period)"
            element = {**w["spec"]["element"], "label": named[:80]} if w["type"] == "kpi" else w["spec"]["element"]
            w = {**w, "title": named, "spec": {**w["spec"], "element": element}}
            alone = render(pub, _spec(title, [w], "Tiles with their own filters"), own)
            if drawn is None:
                drawn = dict(alone, provenance=dict(alone["provenance"], filters={}))
            else:
                drawn["sections"] += alone["sections"]
    if drawn is None:
        raise DataError("invalid", "There is no figure on this page to export.")
    now = datetime.now(UTC)
    drawn["description"] = f"Exported by {actor.name} on {now:%-d %B %Y}. For their use only."
    # The load's label is printed at the foot of every PDF page and on the Excel file's first sheet.
    drawn["provenance"] = dict(drawn["provenance"], load_label=f"{drawn['provenance'].get('load_label') or ''} · "
                               f"exported by {actor.name}".lstrip(" ·"))
    drawn["notes"] = [*[f"{x}: open it in the app." for x in left_out], *notes]
    return drawn


def export(actor: Actor, board_id: str, page_id: str, fmt: str, filters: dict, key: str) -> dict:
    """Queue the file. Answers {job, export}: follow GET /api/v1/jobs/{job}, then download the export."""
    if actor.previewing:
        raise DataError("forbidden", "Nothing is exported while previewing a role.")
    board = service.board(actor, board_id)
    page = next((p for p in board["pages"] if p["id"] == page_id), None)
    if page is None:
        raise DataError("not_found", "No such page.")
    filters = {k: v for k, v in filters.items() if v}
    try:
        job = submit_dashboard_export(lambda: draw(actor, board, page, filters), fmt, key,
                                      {"board_id": board_id, "page_id": page_id, "filters": filters})
    except DataError:
        raise
    except ServiceError as error:
        raise DataError("data_unavailable" if error.status_code >= 500 else "invalid", error.message) from error
    with engine().begin() as conn:
        audit.record(conn, "board.exported", "board", board_id,
                     after={"page": page_id, "format": fmt, "filters": filters, "export": job["resources"]["export_id"]})
    return {"job": job["job_id"], "export": job["resources"]["export_id"], "status": "working"}


def status(actor: Actor, job_id: str) -> dict:
    """working, ready or failed. Carries no figure and no file."""
    from app.jobs import get_job

    try:
        job = get_job(job_id)
    except ServiceError as error:
        raise DataError("not_found", "No such export.") from error
    if job["kind"] != "export" or "board_id" not in job["payload"]:
        raise DataError("not_found", "No such export.")
    state = {"succeeded": "ready", "failed": "failed"}.get(job["status"], "working")
    out = {"job": str(job["id"]), "export": job["payload"]["export_id"], "status": state}
    if state == "failed":
        out["detail"] = (job["error"] or {}).get("message") or "The file could not be made. Try again."
    return out
