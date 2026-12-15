"""Checking a finished task against what its description says. Every verdict comes from `verdicts.py`; no model is asked.

The figure part follows the task's figure on the loads. The rest looks for records in Brain where the description says
to look, by its words and dates, as the people the case belongs to. What was found is kept as references only, and a
check's words count what was found and never name it."""

from __future__ import annotations

import json
from collections.abc import Mapping
from datetime import UTC, date, datetime

from app.brain import BrainError, BrainUnavailable, brain
from app.claims import show
from app.db import all_rows
from app.domain import model_for
from app.modules.figures import service as figures
from app.modules.figures.domains import domains_of_measures
from app.modules.tasks import reading
from app.platform.actor import grants_setting

from . import context, descriptions
from .verdicts import CANNOT_CHECK, CONTRADICTED, NOT_YET, SUPPORTED, Check, of_figure, overall

TARGET = {"gte": "at least", "lte": "at most"}
ONE = {"mail": "one message", "documents": "one document", "meeting": "one meeting", "whatsapp": "one group"}
MANY = {"mail": "messages", "documents": "documents", "meeting": "meetings", "whatsapp": "groups"}


def name_of(person: str | None) -> str:
    if not person:
        return ""
    try:
        return next((p.name for p in brain().people([person])), "")
    except (BrainError, BrainUnavailable):
        return ""


def on_the_loads(link: Mapping, pub) -> tuple[float | None, list[str]]:
    """(the task's figure now, what the newest two loads say of it, newest first)."""
    rows = all_rows("""SELECT publication_id, value, verdict FROM di.tasks_checks WHERE link_id=:l AND as_of<=:a
                       ORDER BY as_of DESC, at DESC LIMIT 2""", {"l": link["id"], "a": pub["as_of"]})
    said = [(str(r["publication_id"]), r["value"], r["verdict"]) for r in rows]
    if not said or said[0][0] != str(pub["id"]):
        value = reading.read(pub, link["kpi"], link["request"])
        said.insert(0, (str(pub["id"]), value, reading.verdict(pub, link["kpi"], link["op"], link["target"], value)))
    if len(said) == 1 and str(link["raised_publication_id"]) != str(pub["id"]) and link["raised_value"] is not None:
        said.append(("", link["raised_value"],
                     "met" if reading.met(link["op"], link["target"], link["raised_value"]) else "not_met"))
    return None if said[0][1] is None else float(said[0][1]), [s[2] for s in said[:2]]


def of_link(link: Mapping, pub) -> tuple[Check, list[dict]]:
    value, said = on_the_loads(link, pub)
    model = model_for(pub["semantic_version"])
    label, unit = model.measures[link["kpi"]]["label"], model.measure_unit(link["kpi"])
    done = link["brain_status"] == "done" and str(link["raised_publication_id"]) != str(pub["id"])
    verdict, day = of_figure(said, done), f"{pub['as_of']:%-d %b %Y}"
    if verdict == CANNOT_CHECK:
        why = "is under review on this load" if value is not None else "has no value in the records"
        return Check("figure", verdict, f"{label}, {link['slice']}: the figure {why}, so nothing is concluded."), []
    stated = f"{label}, {link['slice']}: {show(value, unit)}, target {TARGET[link['op']]} {show(float(link['target']), unit)}"
    agreed = " Two loads agree." if said[:2] == ["met", "met"] else " The task is done and this load reaches it."
    more = {SUPPORTED: agreed, NOT_YET: " This load reaches it; another has to agree.", CONTRADICTED: ""}
    return (Check("figure", verdict, f"{stated}, on the load of {day}.{more[verdict]}", figure=True),
            [{"kind": "figure", "title": stated, "where": f"Load of {day}", "figure": True,
              "side": "against" if verdict == CONTRADICTED else "for"}])


def of_place(place: Mapping, refs: list[dict], answered: bool, linked: bool, confirm: str) -> Check | None:
    """The check of one place the description names. None for the figure of a task that has one: it has its own check."""
    kind, label = place["kind"], place["label"]
    if kind in ("figure", "ledger"):
        return None if linked else Check(kind, CANNOT_CHECK, f"{label}: no figure is tied to this task.")
    if kind not in context.KINDS:
        ask = f" {confirm} can confirm." if confirm else ""
        return Check(kind, CANNOT_CHECK, f"{label}: this cannot be searched from here.{ask}")
    if not answered:
        return Check(kind, CANNOT_CHECK, f"{label}: Brain did not answer, so it was not searched.")
    found = sum(r["kind"] == context.KINDS[kind] for r in refs)
    if not found:
        return Check(kind, NOT_YET, f"{label}: nothing with its words since the task was raised.")
    counted = f"{ONE[kind]} has" if found == 1 else f"{found} {MANY[kind]} have"
    return Check(kind, SUPPORTED, f"{label}: {counted} its words, since the task was raised.")


def summary_of(verdict: str, checks: list[Check]) -> str:
    """In names and directions: a case's header is read by people who may not see its figure."""
    if verdict == SUPPORTED:
        looked = [c for c in checks if c.about in context.KINDS]
        return "Everything it names was checked and found." + (
            " Records were matched by their words and dates: open them to read what they say." if looked else "")
    if verdict == CONTRADICTED:
        return "It is marked done, and its figure has not reached the target."
    if verdict == CANNOT_CHECK:
        return "Nothing it names could be checked here."
    missing = [c for c in checks if c.verdict != SUPPORTED]
    return "Not settled yet: " + "; ".join(dict.fromkeys(c.text.split(":")[0] for c in missing)) + "."


def check_task(t: Mapping, reviewer: str) -> dict:
    """Everything a case keeps of one check of a task."""
    pub, d, link = figures.active_load(), descriptions.current(t), t["link"]
    checks, artifacts, refs, query = [], [], [], None
    scope, reads = "[]", {}
    if link:
        check, artifacts = of_link(link, pub)
        checks.append(check)
        scope = grants_setting(reading.rows_of(pub, link))
        reads = {domain: scope for domain in domains_of_measures([link["kpi"]])}
    if d is None and not link:
        checks.append(Check("description", CANNOT_CHECK, "There is no description of what done looks like."))
    if d:
        answered, searched = False, [p["kind"] for p in d["places"] if p["kind"] in context.KINDS]
        if searched:
            skip = set(context.words_of(t["place"]))
            terms = tuple(w for w in context.words_of(d["what"], t["title"]) if w not in skip)
            since = t["since"].date() if isinstance(t["since"], datetime) else date.today()
            if terms:
                query = context.query_for(t["project_id"], [context.KINDS[k] for k in searched], since,
                                          datetime.now(UTC).date(), terms)
                refs, answered = context.find(dict.fromkeys(p for p in (t["owner"], reviewer, d["confirm"]) if p), query)
            else:
                answered = True         # nothing to search by: no record can be said to be about it
        confirm = name_of(d["confirm"]) if any(p["kind"] not in context.KINDS for p in d["places"]) else ""
        checks += [c for p in d["places"] if (c := of_place(p, refs, answered, bool(link), confirm))]
    verdict = overall(checks)
    return {"verdict": verdict, "summary": summary_of(verdict, checks), "checks": [c.stored() for c in checks],
            "artifacts": artifacts, "refs": refs, "query": query, "plan": None, "explanation": None, "statement": None,
            "computed_scope": scope, "computed_reads": json.dumps(reads), "publication_id": pub["id"]}
