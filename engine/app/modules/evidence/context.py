"""Brain's records around a figure or a task: meetings, mail, WhatsApp, documents and tasks, searched as a person.

Brain decides what a person may open; it answers those records and only a count of the others. What the engine keeps of
a record is its kind and id. Its title is read again, as whoever is looking, every time it is shown: somebody who may
not open it gets a number and nothing else."""

from __future__ import annotations

import logging
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta

from app.brain import BrainError, BrainUnavailable, brain
from app.brain.schemas import ContextItem, ContextQuery
from app.domain import model_for
from app.modules.access import service as access
from app.modules.figures import service as figures
from app.platform.actor import Actor, ScopeGrant
from app.platform.errors import DataError

logger = logging.getLogger(__name__)
MOST = 50                   # what Brain answers at once
DAYS_AROUND = 92            # a figure's context: the last quarter before its load
PROJECTS = 20
# Where a description says to look -> the kind of Brain's records it means.
KINDS = {"mail": "mail", "documents": "document", "meeting": "meeting", "whatsapp": "whatsapp"}
WORDS_OF = {"cash": ("cash", "bank", "payment"), "receivables": ("collections", "instalments", "receivables", "handover"),
            "payables": ("payment", "supplier", "contractor"), "vat": ("vat", "tax"), "close": ("close", "reconciliation"),
            "projects": ("budget", "contractor", "site"), "sales": ("sales", "booking", "broker"),
            "profit": ("revenue", "cost", "margin"), "work": ()}
COMMON = frozenset("""about above after again against amount before below being been between could does done down each
every figure from have having into itself least load made make more most must names project raise raised reach
reached reaches same send sent should some target than that their them then there these they this those through under
until upon were what when where which while whose will with within would your agree loads lower""".split())


@dataclass(frozen=True)
class Found:
    items: tuple[ContextItem, ...]
    hidden: int
    read: bool = True       # False: Brain could not be asked, which is not the same as nothing found


def words_of(*texts: str | None) -> tuple[str, ...]:
    """The words worth searching for: no short or everyday words, and no figure."""
    found: list[str] = []
    for words in texts:
        for word in re.findall(r"[^\W\d_]{4,}", words or ""):
            low = word.casefold()
            if low not in COMMON and low not in found:
                found.append(low)
    return tuple(found[:10])


def search(person: str, query: ContextQuery) -> Found:
    try:
        result = brain().context_search(person, query)
    except (BrainUnavailable, BrainError) as error:
        logger.info("context_not_read %s", type(error).__name__)
        return Found((), 0, read=False)
    return Found(result.items, result.hidden_count)


# -- around a figure ------------------------------------------------------------------------------
def projects_at(place: ScopeGrant | None) -> tuple[str, ...]:
    """The Brain projects a slice is about. None for the group: the search then names no project."""
    if place is None:
        return ()
    _, mappings = access.read_state()
    found = [m["brain_id"] for m in mappings if m["kind"] == "project" and (
        m["business"] == place.business if place.projects is None
        else m["business"] == place.business and set(m["projects"] or ()) & set(place.projects))]
    return tuple(dict.fromkeys(found))


def for_figure(actor: Actor, kpi: str, slice_: str | None, counterparty: str | None = None,
               period: tuple[date, date] | None = None) -> dict:
    """What is around a figure in Brain, as this person: `items` they may open, and how many they may not."""
    pub = figures.active_load()
    if kpi not in model_for(pub["semantic_version"]).measures:
        raise DataError("not_found", "That figure is not in the catalogue.")
    name, _, place = figures.locate(pub, slice_)
    if not figures.sees(actor, kpi, name):
        raise DataError("out_of_scope", "This figure is outside your access.")
    projects = projects_at(place)
    start, end = period or (pub["as_of"] - timedelta(days=DAYS_AROUND), max(pub["as_of"], date.today()))
    out = {"kpi": kpi, "slice": name, "from": start.isoformat(), "to": end.isoformat(), "items": [], "hiddenCount": 0,
           "read": True, "mapped": place is None or bool(projects)}
    if not out["mapped"]:
        return out                      # no project of Brain is mapped here: there is nothing to ask about
    terms = WORDS_OF.get(figures.domain_of(kpi), ()) or words_of(kpi.replace("_", " "))
    for start_at in range(0, max(len(projects), 1), PROJECTS):
        found = search(actor.id, ContextQuery(project_ids=projects[start_at:start_at + PROJECTS], counterparty=counterparty,
                                           period=(start, end), terms=terms, limit=MOST))
        out["items"] += [present(i) for i in found.items]
        out["hiddenCount"] += found.hidden
        out["read"] &= found.read
    return out


def present(item: ContextItem) -> dict:
    out = {"kind": item.kind, "id": item.id, "title": item.title, "link": item.link}
    if item.at:
        out["at"] = item.at
    return out


# -- a case's records --------------------------------------------------------------------------------
def query_for(project: str | None, kinds: Iterable[str], since: date, until: date, terms: tuple[str, ...]) -> dict:
    """The search behind a case, as it is kept: the same one is asked again as each reader."""
    return {"projects": [project] if project else [], "kinds": sorted(set(kinds)), "from": since.isoformat(),
            "to": until.isoformat(), "terms": list(terms)}


def asked(stored: Mapping) -> ContextQuery:
    return ContextQuery(project_ids=tuple(stored["projects"]), terms=tuple(stored["terms"]), kinds=tuple(stored["kinds"]),
                        period=(date.fromisoformat(stored["from"]), date.fromisoformat(stored["to"])), limit=MOST)


def find(people: Iterable[str], stored: Mapping) -> tuple[list[dict], bool]:
    """(references found by any of these people, whether Brain answered at least one of them). No title is kept."""
    refs: dict[tuple[str, str], dict] = {}
    answered = False
    for person in people:
        found = search(person, asked(stored))
        answered |= found.read
        for i in found.items:
            refs.setdefault((i.kind, i.id), {"kind": i.kind, "id": i.id,
                                             "at": i.at.isoformat() if i.at else None})
    return list(refs.values()), answered


def read_as(actor: Actor, stored: Mapping | None, refs: list[Mapping]) -> Found:
    """The references this person may open, with their titles; the rest are a number. If Brain cannot be asked, all of
    them are a number."""
    if not refs or not stored:
        return Found((), 0)
    query = asked(stored)
    days = [datetime.fromisoformat(r["at"]).date() for r in refs if r.get("at")]
    if len(days) == len(refs):          # no wider than needed, so that Brain's limit does not cut one off
        query = replace(query, period=(max(query.period[0], min(days)), min(query.period[1], max(days))))
    found = search(actor.id, replace(query, kinds=tuple(sorted({r["kind"] for r in refs}))))
    wanted = {(r["kind"], r["id"]) for r in refs}
    mine = tuple(i for i in found.items if (i.kind, i.id) in wanted)
    return Found(mine, len(refs) - len(mine), found.read)
