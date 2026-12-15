"""A board from a sentence, and shaping a page by a sentence.

Both queue the job `board_design`, which runs the engine's dashboard designer (app/workflows.run_dashboard) as the
person who asked: one structured model call picks measures and groupings, the compiler checks them. Only what to draw is
kept; what the designer drew, and its figures, are dropped here. A tile the library already has becomes that library
tile; another becomes a tile of the module's own (`bt-`). Each change says its route.

The sentence may hold a figure ("below ninety percent"): it goes to the designer and stays in the job. What is kept as
a title or a description has its figures taken out.
"""

from __future__ import annotations

import re

from app.ai import AzureModels, ModelUnavailable
from app.contracts import Filters
from app.db import engine
from app.domain import model_for
from app.errors import ServiceError
from app.jobs import get_job, submit
from app.modules.figures.domains import domain_of
from app.modules.figures.widgets import GROUP_BY, widget_type
from app.platform import audit
from app.platform.actor import Actor, current_actor
from app.platform.errors import DataError
from app.platform.job_kinds import register_job
from app.platform.outbox import has_figure, without_figures

from . import service, store, tiles

KIND = "board_design"
NO_MODEL = "Building from a sentence needs the language model, which is not set up here. Start from a template, or " \
           "add tiles yourself."
COMPARE = re.compile(r"\b(below|above|over|under|at least|at most|more than|less than|worse than|better than)\s+"
                     r"(AED\s*)?\d[\d.,]*\s*(%|[KMB]\b)?", re.IGNORECASE)


# -- words ---------------------------------------------------------------------------------------
def plain_sentence(words: str) -> str:
    """The app's `plainSentence`: a sentence without its figures or the comparisons that lead to them."""
    out = without_figures(COMPARE.sub("", words))
    out = re.sub(r"\s+([,.;:])", r"\1", out)
    out = re.sub(r"([,;:])(?=[,;:]|$)", "", out)
    out = re.sub(r"\s+", " ", re.sub(r"^[\s,;:]+|[\s,;:]+$", "", out)).strip()
    return "" if has_figure(out) else out


def title_from(words: str) -> str:
    plain = plain_sentence(words)
    short = f"{plain[:46].strip()}…" if len(plain) > 48 else plain
    return short[:1].upper() + short[1:] if short else "New board"


# -- asking -----------------------------------------------------------------------------------------
def _queue(actor: Actor, payload: dict, key: str) -> dict:
    if actor.previewing:
        raise DataError("forbidden", "Nothing can be changed while previewing a role.")
    if not has_model():
        raise DataError("data_unavailable", NO_MODEL)
    try:
        job = submit(KIND, payload, key)
    except ServiceError as error:
        raise _as_data_error(error) from error
    return {"job": job["job_id"], "status": "working"}


def _as_data_error(error: ServiceError) -> DataError:
    if isinstance(error, DataError):
        return error
    if error.status_code >= 500:
        return DataError("data_unavailable", error.message)
    return DataError("not_found" if error.status_code == 404 else "invalid", error.message)


def from_sentence(actor: Actor, sentence: str, key: str) -> dict:
    sentence = sentence.strip()
    if not sentence:
        raise DataError("invalid", "Say what the board should show.")
    return _queue(actor, {"kind": "sentence", "instruction": sentence}, key)


def has_model() -> bool:
    try:
        AzureModels().require_chat()
    except ModelUnavailable:
        return False
    return True


def by_code(conn, actor: Actor, sentence: str) -> dict:
    """The board without a model: the tiles whose figures the sentence names. What was not recognised is said on it."""
    from app.modules.ask import service as ask

    if actor.previewing:
        raise DataError("forbidden", "Nothing can be changed while previewing a role.")
    found = ask.tiles_from_sentence(actor, sentence)
    missed = [words for m in found["missed"] if (words := plain_sentence(m))]
    said = "Made from your words without a language model."
    if missed:
        said += f" Not recognised: {', '.join(missed)}."
    return service.create(conn, actor, title_from(sentence), [t["widget"] for t in found["tiles"]], said[:300])


def shape(actor: Actor, board_id: str, page_id: str, words: str, key: str) -> dict:
    service.refuse_view(board_id)
    words = words.strip()
    if not words:
        raise DataError("invalid", "Say what to change.")
    with engine().connect() as conn:
        b = store.find(conn, actor, board_id)
        store.ensure_editor(actor, b)
        store.live_page(conn, board_id, page_id)
        version = b["version"]
    return _queue(actor, {"kind": "shape", "instruction": words, "board_id": board_id, "page_id": page_id,
                          "version": version}, key)


def answer(actor: Actor, job_id: str) -> dict:
    """Where a design stands: working, ready (with the board, or the changes offered), or failed with a reason."""
    try:
        job = get_job(job_id)
    except ServiceError as error:
        raise DataError("not_found", "No such request.") from error
    if job["kind"] != KIND:
        raise DataError("not_found", "No such request.")
    if job["status"] == "failed":
        error = job["error"] or {}
        code = error.get("code", "")
        down = code.startswith("model") or "unavailable" in code
        return {"job": job_id, "status": "failed", "code": "data_unavailable" if down else "invalid",
                "detail": error.get("message") or "It could not be built. Try again, or start from a template."}
    if job["status"] not in ("succeeded", "needs_clarification"):
        return {"job": job_id, "status": "working"}
    made = job["result"] or {}
    if made.get("status") == "needs_clarification":
        return {"job": job_id, "status": "failed", "code": "invalid", "detail": made["detail"],
                "options": made.get("options", [])}
    out = {"job": job_id, "status": "ready", "notes": made.get("notes", [])}
    if made.get("board"):
        return {**out, "board": service.board(actor, made["board"])}
    return {**out, "changes": made.get("changes", []), "version": made.get("version")}


# -- the job --------------------------------------------------------------------------------------------
def _core(element: dict, kind: str) -> tuple:
    """What makes two elements the same drawing, whatever they are called."""
    def flat(f):
        return tuple(sorted((k, tuple(v) if isinstance(v, list) else (v,)) for k, v in (f or {}).items()))
    if kind == "tile":
        return ("tile", element["measure"], flat(element.get("filters")))
    return ("chart", tuple(element["measures"]), tuple(element.get("group_by") or ()), element.get("series"),
            flat(element.get("filters")))


def _library_match(element: dict, kind: str, library: dict[str, dict]) -> str | None:
    """The library's own tile for this element: the same measures, grouping and filters, and the same period when one
    was asked for. A chart that only differs in how it is drawn is matched on type first."""
    core, best = _core(element, kind), None
    type_ = widget_type(kind, element)
    for id_, w in library.items():
        spec = w["spec"]
        if kind == "tile" and element.get("filters"):
            break                     # a cut figure is named after its cut, which the library's are not
        if spec["kind"] != kind or _core(spec["element"], kind) != core:
            continue
        if element.get("period") and spec["element"].get("period") != element["period"]:
            continue
        if element.get("limit") and spec["element"].get("limit") != element["limit"]:
            continue
        if w["type"] == type_:
            return id_
        best = best or id_
    return best


def _definition(element: dict, kind: str, dm) -> dict | None:
    """The library's shape for an element it does not have, or None when no tile draws it."""
    type_ = widget_type(kind, element)
    if type_ is None:
        return None
    measures = element.get("measures") or [element["measure"]]
    group = element.get("group_by") or []
    title = element.get("title") or element.get("label") or ""
    if not title or has_figure(title):
        title = dm.measures[measures[0]]["label"] + (
            " by " + " and ".join(dm.dimensions[d]["label"].lower() for d in group) if group else "")
    if kind == "tile":
        unsaid = {k: v if isinstance(v, list) else [v] for k, v in (element.get("filters") or {}).items()}
        title = tiles.cut_name(title, {k: v for k, v in unsaid.items()
                                       if not all(str(x).lower() in title.lower() for x in v)}, bool(element.get("label")))
    return {"type": type_, "title": title[:120], "kpi": measures[0], "domain": domain_of(measures[0]),
            "route": "certified" if kind == "tile" and not element.get("filters") else "composed",
            "request": {"kpi": measures[0], **({"groupBy": GROUP_BY.get(group[0], "item")} if group
                                               else {"slice": "Group"})},
            "spec": {"kind": kind, "element": element}, "source": "sentence", "wide": type_ == "table"}


def _elements(spec: dict) -> list[tuple[str, dict]]:
    out = []
    for section in spec["sections"]:
        out += [("tile", t) for t in section.get("tiles", [])]
        out += [("chart", c) for c in section.get("charts", [])]
    return sorted(out, key=lambda pair: pair[0] != "tile")       # figures first, then charts and tables


def page_spec(board_title: str, placed: list[dict], known: dict[str, dict]) -> dict | None:
    """The page as the designer's specification, for it to change. Lists, checklists, work tiles and tracked figures
    are not the designer's to change, so they are left out of it and stay on the page."""
    found, charts = [], []
    for t in placed:
        w = known.get(t["widget"])
        if w is None or w["spec"]["kind"] not in ("tile", "chart"):
            continue
        element = tiles.whole_element(w)
        if w["spec"]["kind"] == "tile":
            found.append(element)
        else:
            charts.append(dict(element, id=t["widget"][:60], title=w["title"]))
    if not found and not charts:
        return None
    sections = [{"title": "Figures", "tiles": found[i:i + 8]} for i in range(0, len(found), 8)]
    sections += [{"title": "Charts", "charts": charts[i:i + 8]} for i in range(0, len(charts), 8)]
    return {"title": board_title[:100], "sections": sections[:8]}


def run(payload, pub, job, model, emit) -> dict:
    from app.workflows import run_dashboard

    actor = current_actor()
    previous, known, placed = None, {}, []
    if payload["kind"] == "shape":
        with engine().connect() as conn:
            b = store.find(conn, actor, payload["board_id"])
            placed = next((p["tiles"] for p in store.layout(conn, [b["id"]])[b["id"]]
                           if p["id"] == payload["page_id"]), [])
        known = tiles.definitions([t["widget"] for t in placed])
        previous = page_spec(b["title"], placed, known)
    result = run_dashboard({"instruction": payload["instruction"], "filters": Filters().model_dump(mode="json")},
                           pub, job["id"], model, emit, previous)
    if result["status"] != "succeeded":
        return {"status": result["status"], "detail": result["clarification"],
                "options": [o.get("label", "") if isinstance(o, dict) else str(o) for o in result.get("options") or []],
                "notes": []}
    # Only what to draw goes on: the drawn dashboard and its figures stay out of the job's result.
    dm, library = model_for(pub["semantic_version"]), tiles.library()
    wanted = [{"kind": k, "element": e, "widget": _library_match(e, k, library)} for k, e in _elements(result["spec"])]
    out, notes = [], [n for n in result["notes"] if not has_figure(n)]
    for item in wanted:
        if item["widget"] is None and (d := _definition(item["element"], item["kind"], dm)) is None:
            notes.append(f"Left out: {item['element'].get('title') or 'a chart'}, which a board has no tile for.")
            continue
        elif item["widget"] is None:
            item["definition"] = d
        out.append(item)
    return {"status": "succeeded", "notes": notes, "wanted": out, "title": without_figures(result["title"] or "")}


def persist(conn, job, result) -> dict:
    """In the transaction that marks the job done: make the tiles, then the board, or the list of changes."""
    if result.get("status") != "succeeded" or "wanted" not in result:
        return result
    actor, payload = current_actor(), job["payload"]
    wanted = result.pop("wanted")
    title = result.pop("title", "")
    if payload["kind"] == "sentence":
        ids = list(dict.fromkeys(i["widget"] or tiles.make(conn, actor, i["definition"]) for i in wanted))
        if not ids:
            return {"status": "needs_clarification", "detail": "No figure was recognised. Name one: collections, "
                    "overdue, cash, payables, VAT or close.", "options": [], "notes": result["notes"]}
        plain = plain_sentence(payload["instruction"])
        made = service.create(conn, actor, title_from(payload["instruction"]) if plain else title or "New board", ids,
                              f"Built from: “{plain[:260]}”" if plain else None, trusted=True)
        audit.record(conn, "board.designed", "board", made["id"], after={"tiles": ids, "job": str(job["id"])})
        return {**result, "board": made["id"]}
    b = store.find(conn, actor, payload["board_id"])
    placed = next((p["tiles"] for p in store.layout(conn, [b["id"]])[b["id"]] if p["id"] == payload["page_id"]), [])
    known = tiles.definitions([t["widget"] for t in placed])
    result.update(changes=_changes(conn, actor, placed, known, wanted), version=b["version"])
    return result


def _changes(conn, actor: Actor, placed: list[dict], known: dict[str, dict], wanted: list[dict]) -> list[dict]:
    on = {t["widget"]: known[t["widget"]] for t in placed
          if t["widget"] in known and known[t["widget"]]["spec"]["kind"] in ("tile", "chart")}
    cores = {id_: _core(tiles.whole_element(w), w["spec"]["kind"]) for id_, w in on.items()}
    kept, fresh = set(), []
    for item in wanted:
        core = _core(item["element"], item["kind"])
        same = next((i for i, c in cores.items() if i not in kept and c == core and (
            not item["element"].get("period") or known[i]["spec"]["element"].get("period") == item["element"]["period"])
            and known[i]["type"] == widget_type(item["kind"], item["element"])), None)
        if same:
            kept.add(same)
        else:
            fresh.append(item)
    gone = [i for i in on if i not in kept]
    library, out = tiles.library(), []
    for item in fresh:
        if item["widget"] in on and item["widget"] in kept:
            continue
        w = library.get(item["widget"]) if item["widget"] else item["definition"]
        id_ = item["widget"] or tiles.make(conn, actor, w)
        # It takes the place of the tile the designer changed: the same id, or the same first measure and type.
        old = next((g for g in gone if item["element"].get("id") == g[:60]), None) or next(
            (g for g in gone if on[g]["kpi"] == w["kpi"] and (on[g]["type"] == "kpi") == (w["type"] == "kpi")), None)
        if old:
            gone.remove(old)
            text_ = f"Change “{on[old]['title']}” to “{w['title']}”" if on[old]["title"] != w["title"] \
                else f"Change how “{w['title']}” is drawn"
            out.append({"kind": "change", "widget": id_, "replaces": old, "text": text_, "route": w["route"]})
        else:
            out.append({"kind": "add", "widget": id_, "text": f"Add “{w['title']}”", "route": w["route"]})
    out += [{"kind": "remove", "widget": g, "text": f"Remove “{on[g]['title']}”", "route": on[g]["route"]} for g in gone]
    return out


register_job(KIND, run, persist)
