"""Search across the app, by name. Each module lists what this person may open and this one only matches words, so a
title they may not open never appears, and nothing is counted as hidden. No figure is read or matched."""

from __future__ import annotations

import logging
from collections.abc import Callable, Iterable

from app.domain import model_for
from app.modules.ask.match import fold, names, tokens
from app.modules.ask.service import lazy
from app.modules.figures import service as figures
from app.platform.actor import Actor, acting_as
from app.platform.errors import DataError
from app.platform.outbox import without_figures

logger = logging.getLogger("tdi.search")
LIMIT = 5
CASES = 200


def _kpis(actor: Actor, words: str) -> Iterable[dict]:
    """The KPIs whose figures this person sees, by label or by the words people use for them."""
    measures = model_for(figures.active_load()["semantic_version"]).measures
    known, asked = names(measures), set(tokens(words))
    for k in figures.kpis(actor):
        if not k["visible"] or k["id"] not in known:
            continue
        yield {"id": k["id"], "title": k["label"], "detail": k["signoff"], "also": asked <= known[k["id"]].known, "ask": known[k["id"]].ask}


def _boards(actor: Actor, words: str) -> Iterable[dict]:
    if not actor.has("boards"):
        return
    from app.modules.boards import service as boards

    for b in boards.boards(actor):
        yield {"id": b["id"], "title": b["title"], "detail": "Finance view" if str(b["id"]).startswith("view-") else None}


def _lenses(actor: Actor, words: str) -> Iterable[dict]:
    if not actor.has("lens"):
        return
    from app.modules.lens import service as lens

    for row in lens.lenses(actor):
        yield {"id": row["id"], "title": row["name"], "detail": "Paused" if row.get("status") == "paused" else None}


def _signals(actor: Actor, words: str) -> Iterable[dict]:
    if not actor.has("lens"):
        return
    from app.modules.lens import signals

    for row in signals.find(actor, "open"):
        yield {"id": str(row["id"]), "title": row["headline"], "detail": None, "more": row["slice"]}


def _rooms(actor: Actor, words: str) -> Iterable[dict]:
    search = lazy("app.modules.rooms.service", "search")
    if not actor.has("rooms") or search is None:
        return
    for row in search(actor, words, LIMIT):
        yield {"id": row["id"], "title": row["title"], "detail": "Closed" if row["state"] in ("closed", "archived") else None}


def _cases(actor: Actor, words: str) -> Iterable[dict]:
    listed, present = lazy("app.modules.evidence.cases", "listed"), lazy("app.modules.evidence.cases", "present")
    if not actor.has("evidence") or listed is None:
        return
    for row in listed(actor, "all", None, CASES):
        case = present(actor, row, full=False)      # a claim on a figure outside their access reads as closed here
        yield {"id": case["id"], "title": without_figures(case["subject"]), "detail": "Decided" if case.get("decision") else None}


SOURCES: dict[str, Callable[[Actor, str], Iterable[dict]]] = {
    "kpi": _kpis, "board": _boards, "signal": _signals, "lens": _lenses, "room": _rooms, "case": _cases}


def score(words: str, title: str, more: str = "") -> int:
    """3: the title starts with the words; 2: it holds them in order; 1: it holds the start of every one; 0: no."""
    wanted, at = fold(words), fold(title)
    if not wanted:
        return 0
    if at.startswith(wanted):
        return 3
    if f" {wanted}" in at:
        return 2
    held = [*at.split(), *fold(more or "").split()]
    return int(all(any(h.startswith(w) for h in held) for w in wanted.split()))


def search(actor: Actor, words: str) -> list[dict]:
    """[{type, id, title, detail?, ask?}], the best match first, at most five of a kind."""
    if len(fold(words)) < 2:
        return []
    out = []
    with acting_as(actor):
        for place, (type_, source) in enumerate(SOURCES.items()):
            try:
                found = [(score(words, r["title"], r.pop("more", "")) or int(r.pop("also", False)), r)
                         for r in source(actor, words)]
            except DataError as error:
                logger.warning("search_source_failed type=%s code=%s", type_, error.code)
                continue                # one module that cannot answer does not stop the others
            best = sorted((f for f in found if f[0]), key=lambda f: -f[0])[:LIMIT]
            out += [(-points, place, {"type": type_, **{k: v for k, v in r.items() if v is not None and k != "also"}})
                    for points, r in best]
    return [row for _, _, row in sorted(out, key=lambda x: x[:2])]
