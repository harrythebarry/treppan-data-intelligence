"""What a tile draws: the widget library, the tiles made from a sentence (`bt-`), a template's figures of one business,
project or kind (`tt-`), the work tiles (`wk-`), the nine finance views as boards, and the templates. Definitions only; a figure is always read by the figures service."""

from __future__ import annotations

import json
import time
from functools import lru_cache

from sqlalchemy import text

from app.db import engine
from app.domain import registry_model
from app.modules.figures import service as figures
from app.modules.figures.domains import domain_of
from app.modules.figures.widgets import TRACKED_PREFIX, _slug, cut_name, stored_widgets
from app.platform.actor import Actor
from app.platform.errors import DataError
from app.platform.outbox import has_figure, without_figures
from app.semantic_model import measure_states

MADE_PREFIX = "bt-"
CUT_PREFIX = "tt-"
WORK_PREFIX = "wk-"
VIEW_PREFIX = "view-"
VIEW_OWNER = "system:finance"
LIBRARY_SECONDS = 30
_library: dict = {"at": 0.0, "value": None}


def library() -> dict[str, dict]:
    """The stored widget library by id, kept for half a minute."""
    if _library["value"] is None or time.monotonic() - _library["at"] > LIBRARY_SECONDS:
        found = {w["id"]: w for w in stored_widgets()}
        if not found:
            return found
        _library.update(at=time.monotonic(), value=found)
    return _library["value"]


def forget_library() -> None:
    _library.update(at=0.0, value=None)


def made(ids) -> dict[str, dict]:
    ids = [i for i in ids if i.startswith(MADE_PREFIX)]
    if not ids:
        return {}
    with engine().connect() as conn:
        return {r["id"]: dict(r["definition"], id=r["id"]) for r in conn.execute(text(
            "SELECT id, definition FROM di.boards_widgets WHERE id = ANY(:ids)"), {"ids": ids}).mappings()}


def definitions(ids) -> dict[str, dict]:
    """Definitions by id for the ids known here. A tracked or a work tile has none."""
    ids = list(dict.fromkeys(ids))
    known = library()
    cut = cut_tiles()
    return {i: known[i] for i in ids if i in known} | {i: cut[i] for i in ids if i in cut} | made(ids)


def size_of(widget_id: str, w: dict | None) -> str:
    if widget_id.startswith(WORK_PREFIX):
        return "half"
    if w is None or w["type"] == "kpi":
        return "kpi"
    return "wide" if w.get("wide") else "half"


def whole_element(w: dict) -> dict:
    """The tile's element with the place it is cut to written as a filter, as the designer and an export read it."""
    element, place = dict(w["spec"]["element"]), w["spec"].get("place")
    if place:
        element["filters"] = {**(element.get("filters") or {}), place: [w["request"]["slice"]]}
    return element


def present(w: dict) -> dict:
    """A definition as the app's Widget, for a tile the library does not list."""
    return {k: v for k, v in w.items() if k not in ("spec", "source")}


def title_of(widget_id: str, w: dict | None) -> str:
    if w is not None:
        return w["title"]
    return "Open work" if widget_id.startswith(WORK_PREFIX) else "A figure of your own task"


def certified(w: dict | None, states: dict) -> bool:
    """A tile that keeps a board certified: on certified KPIs only, by the certified route."""
    return bool(w) and w["route"] == "certified" and all(
        states.get(m, {}).get("state") == "certified" for m in figures.widget_measures(w))


def uncertified(ids) -> list[str]:
    """The tiles among these that are not certified, by id."""
    ids = list(dict.fromkeys(ids))
    found, states = definitions(ids), measure_states(figures.active_load())
    return [i for i in ids if not certified(found.get(i), states)]


# -- the library's own ids for a dashboard's elements --------------------------------------------
def _ids_of(raw: dict, known: dict) -> list[str]:
    """The library ids of a view's or a template's elements, by the same rule the library names them with."""
    out, cut = [], cut_tiles()
    for section in raw.get("sections", []):
        for tile in section.get("tiles", []):
            own = _cut_id(raw, tile)
            out.append(own if own in cut else f"w-{_slug(tile['measure'])}")
        for chart in section.get("charts", []):
            out.append(f"w-{raw['id']}-{chart['id']}".replace("_", "-"))
    if raw["id"] == "close_and_controls":
        out += ["w-close-entities", "w-close-checklist"]
    return [i for i in dict.fromkeys(out) if i in known or i in cut]


@lru_cache(maxsize=1)
def _registry():
    return registry_model()


# -- a figure of one business, project or kind ----------------------------------------------------
def _cut_id(raw: dict, tile: dict) -> str:
    label = f"-{_slug(tile['label'])}" if tile.get("label") else ""
    return f"{CUT_PREFIX}{_slug(raw['id'])}-{_slug(tile['measure'])}{label}"


@lru_cache(maxsize=1)
def cut_tiles() -> dict[str, dict]:
    """The filtered figures of the views and templates, one definition for each place it stands in. A figure of a single business or
    project is asked as that slice: its level, rows and trend are then the slice's own."""
    model, out = _registry(), {}
    for raw in (*model.dashboards.values(), *model.templates.values()):
        for section in raw.get("sections", []):
            for tile in section.get("tiles", []):
                if not tile.get("filters") or tile["measure"] not in model.measures:
                    continue
                rest = {k: list(v) if isinstance(v, (list, tuple)) else [v] for k, v in tile["filters"].items()}
                label = tile.get("label") or model.measures[tile["measure"]].get("label", tile["measure"])
                title = cut_name(model, label, rest, bool(tile.get("label")))
                place = next((k for k in ("project", "business") if len(rest.get(k, ())) == 1), None)
                slice_ = rest.pop(place)[0] if place else "Group"
                element = {k: v for k, v in tile.items() if k not in ("filters", "label")}
                if raw.get("default_period") and not element.get("period"):
                    element["period"] = raw["default_period"]
                if rest:
                    element["filters"] = rest
                at = _cut_id(raw, tile)
                out[at] = {"id": at, "type": "kpi", "title": title[:120], "kpi": tile["measure"],
                           "domain": domain_of(tile["measure"]), "route": "certified",
                           "request": {"kpi": tile["measure"], "slice": slice_},
                           "source": f"template:{raw['id']}",
                           "spec": {"kind": "tile", "element": element, **({"place": place} if place else {})}}
    return out


def cut_tile(actor: Actor, widget_id: str) -> dict | None:
    """Names and filters only, as in the library: what it draws is the reader's."""
    return cut_tiles().get(widget_id)


def finance_views() -> list[dict]:
    """The nine finance views: id, title, description and the library tiles on each."""
    known = library()
    return [{"id": raw["id"], "title": raw["title"], "description": without_figures(raw.get("description") or ""),
             "widgets": _ids_of(raw, known)} for raw in _registry().dashboards.values()]


def templates() -> list[dict]:
    known = library()
    out = []
    for raw in _registry().templates.values():
        widgets = _ids_of(raw, known)
        if widgets:
            title = raw["title"] if not has_figure(raw["title"]) else without_figures(raw["title"])
            cut = cut_tiles()
            out.append({"id": raw["id"], "title": title, "own": [present(cut[i]) for i in widgets if i in cut],
                        "question": without_figures(raw.get("description") or ""), "widgets": widgets,
                        "category": raw.get("category"), "audience": raw.get("audience")})
    return out


def openable(actor: Actor, widget_id: str) -> str:
    """Check that a widget can be placed by this person; answers its size. Placing one they cannot see is allowed,
    as in the library: it draws closed for them."""
    if widget_id.startswith(WORK_PREFIX):
        from . import work

        work.describe(actor, widget_id)
        return "half"
    if widget_id.startswith(TRACKED_PREFIX):
        figures.widget(actor, widget_id)        # only their own task's
        return "kpi"
    if widget_id.startswith(MADE_PREFIX):
        return size_of(widget_id, figures.widget(actor, widget_id))
    w = cut_tiles().get(widget_id) or library().get(widget_id)
    if w is None:
        raise DataError("not_found", "No such widget.")
    return size_of(widget_id, w)


def make(conn, actor: Actor, definition: dict) -> str:
    return conn.execute(text(
        "INSERT INTO di.boards_widgets(definition, made_by) VALUES(CAST(:d AS jsonb), :by) RETURNING id"),
        {"d": json.dumps(definition), "by": actor.id}).scalar_one()
