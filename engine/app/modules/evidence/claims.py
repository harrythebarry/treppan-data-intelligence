"""A statement checked against the data. One that code can read whole ("Collections vs plan is 92% at Treppan Tower") is
checked at once, without a model. Any other is restated by the model as assertions, in a background job; code tests each
one, decides the verdict and writes what was found. The model may word an explanation afterwards. It is kept only when
it names no other verdict, so nothing a model writes can change one (`verdicts.py`)."""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Mapping

from sqlalchemy import text

from app.ai import AzureModels, explain
from app.claims import ClaimAssertion, ClaimPlan, Evaluator, evidence_tables, plan_claim, show
from app.db import all_rows, engine
from app.domain import model_for
from app.errors import ModelUnavailable, ServiceError
from app.jobs import submit
from app.modules.figures import service as figures
from app.modules.figures.domains import domains_of_measures, rows_open
from app.platform import audit, lifecycle
from app.platform.actor import (
    Actor,
    acting_as,
    current_actor,
    current_reads,
    grants_setting,
    intersect,
)
from app.platform.errors import DataError
from app.platform.http import check_version
from app.platform.job_kinds import register_job
from app.platform.people import actor_for_person
from app.workflows import (
    catalogue,
    context_values,
    dimension_list,
    period_list,
    rules_of,
    value_names,
)

from . import cases
from .verdicts import CANNOT_CHECK, CONTRADICTED, FROM_CLAIM, Check

logger = logging.getLogger(__name__)
JOB = "evidence_claim"
NO_MODEL = ("This statement needs the language model to read it, and none is set up here. Say it as one figure that can be "
            "checked without it, such as the KPI, a place and a number.")
FAILED = "The check did not finish. Check it again."

# -- reading a statement without a model ------------------------------------------------------------
FILLER = frozenset("""the a an is are was at of for in on our we have has been stands stood now currently today to date vs versus
against total about around roughly approximately some all overall group whole it its with came""".split())
OPERATORS = (("ge", r"at least|no less than|not less than|a minimum of"), ("le", r"at most|no more than|not more than|up to"),
             ("gt", r"more than|above|over|exceeds?|higher than"), ("lt", r"less than|below|under|lower than"))
PERIODS = (("last_month", r"last month"), ("this_month", r"this month"), ("last_quarter", r"last quarter"),
           ("this_quarter", r"this quarter"), ("year_to_date", r"this year|year to date|so far this year|ytd"),
           ("last_12_months", r"(?:the )?last (?:12|twelve) months"))
MONTHS = ("january february march april may june july august september october november december").split()
SCALE = {"k": 1e3, "thousand": 1e3, "m": 1e6, "mn": 1e6, "million": 1e6, "bn": 1e9, "b": 1e9, "billion": 1e9}
NUMBER = re.compile(r"(?P<aed>aed\s*)?(?P<minus>-)?(?P<n>\d[\d,]*(?:\.\d+)?)\s*(?P<u>%|per ?cent\b|billion\b|bn\b|b\b|million\b|"
                    r"mn\b|m\b|thousand\b|k\b|days?\b)?(?P<aed2>\s*aed\b)?")


def found_period(words: str, as_of) -> tuple[str | None, str, int]:
    """(the period named, the words without it, how many were named)."""
    named: list[str] = []

    def take(pattern: str, value) -> None:
        nonlocal words
        def note(match):
            named.append(value(match) if callable(value) else value)
            return " "
        words = re.sub(pattern, note, words)

    for key, pattern in PERIODS:
        take(rf"\b(?:{pattern})\b", key)
    take(r"\bq([1-4])\s+(20\d\d)\b", lambda m: f"{m[2]}-Q{m[1]}")
    months = "|".join(MONTHS)
    take(rf"\b({months})\s+(20\d\d)\b", lambda m: f"{m[2]}-{MONTHS.index(m[1]) + 1:02d}")
    take(rf"\bin ({months})\b", lambda m: (
        f"{as_of.year - (MONTHS.index(m[1]) + 1 > as_of.month)}-{MONTHS.index(m[1]) + 1:02d}"))
    take(r"\bin (20\d\d)\b", lambda m: m[1])
    return (named[0] if named else None), words, len(named)


def read_plainly(words: str, kpi: str, pub) -> tuple[ClaimPlan, str] | None:
    """(the plan, the slice) of a statement that is one figure against one number, or None. Every word has to be
    understood: a place or a condition that is not known here is never passed over."""
    model = model_for(pub["semantic_version"])
    measure, unit = model.measures[kpi], model.measure_unit(kpi)
    rest = " " + figures.fold(re.sub(r"[“”\"'’?!;:()]", " ", words.replace("−", "-"))) + " "
    slice_, org = figures.GROUP, figures.organisation(pub)
    names = {n for e in org["entities"] for n in (e["entity_name"], e["business"])}
    names |= {p["project_name"] for p in org["projects"]}
    known = sorted((figures.fold(measure["label"]), *(figures.fold(n) for n in names)), key=len, reverse=True)
    places = []
    for name in known:
        if re.search(rf"\b{re.escape(name)}\b", rest):
            rest = re.sub(rf"\b{re.escape(name)}\b", " ", rest)
            if name != figures.fold(measure["label"]):
                places.append(name)
    if len(places) > 1:
        return None
    slice_ = places[0] if places else slice_
    period, rest, periods = found_period(rest, pub["as_of"])
    if periods > 1 or (period and measure["kind"] == "balance"):
        return None
    operator = "eq"
    for key, pattern in OPERATORS:
        rest, hits = re.subn(rf"\b(?:{pattern})\b", " ", rest)
        if hits > 1 or (hits and operator != "eq"):
            return None
        operator = key if hits else operator
    numbers = list(NUMBER.finditer(rest))
    if len(numbers) != 1:
        return None
    found = numbers[0]
    said = (found["u"] or "").replace(" ", "").rstrip("s")
    value = float(found["n"].replace(",", "")) * SCALE.get(said, 1) * (-1 if found["minus"] else 1)
    money = bool(found["aed"] or found["aed2"])
    fits = {"%": said in ("%", "percent") and not money, "AED": money or said in SCALE, "days": said == "day" and not money
            }.get(unit, not said and not money)
    if not fits:
        return None
    rest = rest[:found.start()] + " " + rest[found.end():]
    label = set(re.findall(r"[a-z]+", figures.fold(measure["label"])))
    if set(re.findall(r"[^\W_]+", rest)) - FILLER - label:
        return None
    item = ClaimAssertion(text="", kind="level", measure=kpi, operator=operator, threshold=value,
                          period=None if measure["kind"] == "balance" else period or figures.default_period(measure))
    return ClaimPlan(claim="", testable=True, assertions=[item]), slice_


# -- testing it ----------------------------------------------------------------------------------------
def place_for(actor: Actor, pub, kpi: str, slice_: str) -> tuple[str, dict, object]:
    """Refused unless the person has View on the figure there: a check reads more than the one figure of a task."""
    name, page, place = figures.locate(pub, slice_)
    if figures.level_on(actor, kpi, place, name) != "view":
        raise DataError("out_of_scope", "This figure is outside your access.")
    rows = rows_open(actor, domains_of_measures([kpi]))
    if place is None and rows != "*":
        # "Group" for somebody who sees one company or project is that one, by its name.
        only = rows[0] if len(rows) == 1 else None
        if only and (only.projects is None or len(only.projects) == 1):
            return figures.locate(pub, only.projects[0] if only.projects else only.business)
        name = "The places you see"
    return name, page, place


def evaluate(actor: Actor, pub, plan: ClaimPlan, slice_: str, kpi: str, job_id: str | None = None) -> tuple[dict, dict]:
    """(what the claim checker found, what a case keeps of it). Read as the person, and only the place it is about, so
    that what is stored names the rows it rests on."""
    name, page, place = place_for(actor, pub, kpi, slice_)
    reader = actor if place is None else actor.with_scope(intersect(actor.scope, (place,)))
    with acting_as(reader):
        found = Evaluator(pub, page, job_id).evaluate(plan)
        domains = domains_of_measures(dict.fromkeys([kpi, *(m for a in found["assertions"] for m in a["measures"]
                                                           if m in figures._model(pub).measures)]))
        reads = {d: grants_setting(rows_open(reader, [d])) for d in domains}
        reads |= {d: grants_setting(rows) for d, rows in current_reads().items() if d not in reads and job_id}
    day = f"{pub['as_of']:%-d %b %Y}"
    checks, artifacts = [], []
    for item, assertion in zip(plan.assertions, found["assertions"], strict=True):
        verdict = FROM_CLAIM[assertion["verdict"]]
        checks.append(Check("figure", verdict, f"{assertion['finding']} {assertion['test']}".strip(), figure=True))
        for fig in [f for f in assertion["figures"] if f["role"] in ("actual", "member") and f["value"] is not None][:2]:
            artifacts.append({"kind": "figure", "title": f"{fig['label']}, {name}: {show(fig['value'], fig['unit'])}",
                              "where": f"Load of {day}", "figure": True,
                              "side": "against" if verdict == CONTRADICTED else "for"})
    verdict = FROM_CLAIM[found["verdict"]] if checks else CANNOT_CHECK
    label = figures._model(pub).measures[kpi]["label"]
    summary = (f"Checked against {label}, {name}, on the load of {day}." if checks
               else "The data cannot decide this statement. Say it with a figure and a period.")
    if any("under review" in c for c in found["caveats"]):
        summary += " The figure is under review on this load, so the verdict may change."
    return found, {"verdict": verdict, "summary": summary, "checks": [c.stored() for c in checks], "artifacts": artifacts,
                   "refs": [], "query": None, "plan": wordless(plan), "explanation": None, "slice": name,
                   "computed_scope": grants_setting(reader.scope if place is None else (place,)),
                   "computed_reads": json.dumps(reads), "publication_id": pub["id"]}


def wordless(plan: ClaimPlan) -> dict:
    """The plan without the statement's words, which belong to whoever may read where it was said."""
    kept = plan.model_dump(mode="json") | {"claim": "", "reason": None}
    kept["assertions"] = [a | {"text": ""} for a in kept["assertions"]]
    return kept


def restate(model, words: str, pub) -> ClaimPlan:
    """What the statement claims, as assertions the compiler can test. The one thing a model decides here."""
    sm = figures._model(pub)
    return plan_claim(model, words, pub, {}, [], [], catalogue(sm), dimension_list(sm), period_list(pub), value_names(pub),
                      rules_of(sm))


def explained(model, pub, words: str, plan: ClaimPlan, found: Mapping) -> str | None:
    """The model's words on verdicts it was given. Left out when it cannot ground them in the figures."""
    try:
        told = explain(model, words, evidence_tables(found),
                       {"route": "claim", "overall_verdict": found["verdict_label"], "testable": plan.testable,
                        "verdicts_in_order": [a["verdict_label"] for a in found["assertions"]],
                        "caveats_decided": found["caveats"], "rules": rules_of(figures._model(pub))},
                       task="claim", context_values=context_values(pub))
    except ServiceError as error:
        logger.info("claim_not_explained %s", error.code)
        return None
    return " ".join(p.strip() for p in told.get("paragraphs") or [] if p.strip())[:2000] or None


# -- a claim case ------------------------------------------------------------------------------------------
def words_of(actor: Actor, body: Mapping) -> tuple[str, dict | None]:
    """(the statement, where it is held). One held in a meeting or a room is read there as the person, not taken from
    what the browser sent."""
    source = {k: v for k, v in (body.get("source") or {}).items() if v}
    if not source:
        if not body["text"]:
            raise DataError("invalid", "Write the statement to check.")
        return body["text"], None
    if set(source) not in ({"meeting", "statement"}, {"room", "message"}):
        raise DataError("invalid", "Say which meeting and statement, or which room and message.")
    words = cases.statement_in(actor, source)
    if words is None:
        raise DataError("not_found", "No such statement, or it is outside your access.")
    return words, source


def model_ready() -> None:
    try:
        AzureModels().require_chat()
    except ModelUnavailable as error:
        raise DataError("data_unavailable", NO_MODEL) from error


def open_claim(conn, actor: Actor, body: Mapping) -> str:
    """Check a statement and open its case, for the person who asked to review. Without a plain reading it waits for
    `queue`, which the route calls once this is written."""
    pub = figures.active_load()
    model = figures._model(pub)
    if body["kpi"] not in model.measures:
        raise DataError("not_found", "That figure is not in the catalogue.")
    if not figures.sees(actor, body["kpi"]):
        raise DataError("out_of_scope", "This figure is outside your access.")
    words, source = words_of(actor, body)
    plain = read_plainly(words, body["kpi"], pub)
    result = None
    if plain:
        result = evaluate(actor, pub, plain[0], plain[1], body["kpi"])[1]
    else:
        place_for(actor, pub, body["kpi"], figures.GROUP)
        model_ready()
    label = model.measures[body["kpi"]]["label"]
    case_id = conn.execute(text("""INSERT INTO di.evidence_cases(kind,state,name,said_where,source,kpi,slice,verdict,reviewer,
                                      claimant,created_by)
                                   VALUES('claim',:st,:n,:w,CAST(:src AS jsonb),:k,:s,:v,:me,:me,:me) RETURNING id"""),
                           {"st": "checked" if result else "checking", "n": "Claim check" if source else f"Claim check: {label}", "w": body["where"] or None,
                            "src": json.dumps(source) if source else None, "k": body["kpi"],
                            "s": result["slice"] if result else None, "v": result["verdict"] if result else CANNOT_CHECK,
                            "me": actor.id}).scalar_one()
    statement = None if source else words
    cases.store(conn, case_id, {**(result or waiting(pub)), "statement": statement}, "checked" if result else "checking")
    audit.record(conn, "claim.checked" if result else "claim.check_asked", "case", case_id,
                 after=None if source else {"kpi": body["kpi"], **({"verdict": result["verdict"]} if result else {})})
    if source and source.get("room"):
        from app.modules.rooms import service as rooms

        rooms.link_case(conn, actor, source["room"], source["message"], case_id)
    return case_id


def waiting(pub) -> dict:
    return {"verdict": CANNOT_CHECK, "summary": "Being checked against the data.", "checks": [], "artifacts": [], "refs": [],
            "query": None, "plan": None, "explanation": None, "computed_scope": "[]", "computed_reads": "{}",
            "publication_id": pub["id"]}


def queue(case_id: str, again: str = "") -> None:
    """Hand a waiting claim to the worker, as the current person. Asked twice, it is one job."""
    row = next(iter(all_rows("SELECT state, version FROM di.evidence_cases WHERE id=:c", {"c": case_id})), None)
    if row and row["state"] == "checking":
        submit(JOB, {"case": case_id}, f"{case_id}:{row['version']}{again}")


def rerun(conn, actor: Actor, row: Mapping) -> None:
    """Check it again on the newest load. A statement code can read is settled here; the model's restatement of any
    other is kept from its first check, so the same assertions are tested."""
    pub = figures.active_load()
    words, plan, slice_ = row["statement"], None, row["slice"] or figures.GROUP
    if row["source"]:
        words = cases.statement_in(actor, row["source"])
    if row["plan"]:
        plan = ClaimPlan.model_validate(row["plan"])
    elif words and (plain := read_plainly(words, row["kpi"], pub)):
        plan, slice_ = plain
    if plan is None:
        if not words:
            raise DataError("not_found", "The statement can no longer be read where it was said.")
        model_ready()
        cases.store(conn, row["id"], {**waiting(pub), "statement": row["statement"]}, "checking")
        return
    result = evaluate(actor, pub, plan, figures.GROUP if slice_ == "The places you see" else slice_, row["kpi"])[1]
    keep = row["explanation"] if result["verdict"] == row["verdict"] and str(pub["id"]) == str(row["publication_id"]) else None
    cases.store(conn, row["id"], {**result, "statement": row["statement"], "explanation": keep})


def run(payload, pub, job, model, emit) -> dict:
    """The job: restate (model), test (code), explain (model), as the person who asked."""
    actor = current_actor()
    row = next(iter(all_rows(f"{cases.JOINED} WHERE c.id=:c", {"c": payload["case"]})), None)
    if row is None or row["state"] != "checking" or row["claimant"] != actor.id:
        return {"case": payload["case"], "dropped": True}
    words = cases.statement_in(actor, row["source"]) if row["source"] else row["statement"]
    if not words:
        return {"case": row["id"], "failed": "The statement can no longer be read where it was said."}
    try:
        emit("planning_claim")
        plan = restate(model, words, pub)
        emit("gathering_evidence")
        found, result = evaluate(actor, pub, plan, figures.GROUP, row["kpi"], str(job["id"]))
        if found["assertions"] and not row["source"]:
            # Its words could repeat the statement, so a statement kept elsewhere is never explained here.
            emit("explaining_results")
            result["explanation"] = explained(model, pub, words, plan, found)
    except (ServiceError, DataError) as error:
        if getattr(error, "code", "") in ("model_rate_limit", "model_timeout") and job.get("attempts", 1) < 3:
            raise
        logger.info("claim_not_checked %s", getattr(error, "code", ""))
        code = getattr(error, "code", "")
        return {"case": row["id"], "failed": NO_MODEL if isinstance(error, ModelUnavailable) else
                "It needs figures outside your data access." if code == "out_of_scope" else FAILED}
    return {"case": row["id"], "check": {**result, "publication_id": str(pub["id"])}}


def persist(conn, job, result: dict) -> dict:
    """Write what was found, if the claim still waits for it. The job's own record keeps no figure and no words."""
    row = conn.execute(text("""SELECT c.state, c.decision, c.deleted_at, c.source, k.statement FROM di.evidence_cases c
                               JOIN di.evidence_checks k ON k.case_id=c.id WHERE c.id=:c FOR UPDATE OF c"""),
                       {"c": result["case"]}).mappings().first()
    if row and row["state"] == "checking" and not row["decision"] and not row["deleted_at"]:
        if result.get("failed"):
            fail(conn, result["case"], result["failed"])
        elif check := result.get("check"):
            cases.store(conn, result["case"], {**check, "statement": row["statement"]})
            conn.execute(text("UPDATE di.evidence_cases SET slice=:s WHERE id=:c"), {"s": check["slice"], "c": result["case"]})
            audit.record(conn, "claim.checked", "case", result["case"],
                         after=None if row["source"] else {"verdict": check["verdict"]})
    return {k: v for k, v in result.items() if k != "check"}


def fail(conn, case_id: str, words: str = FAILED) -> None:
    conn.execute(text("UPDATE di.evidence_cases SET state='failed', version=version+1, updated_at=now() WHERE id=:c"),
                 {"c": case_id})
    conn.execute(text("UPDATE di.evidence_checks SET summary=:s WHERE case_id=:c"), {"c": case_id, "s": words})


def settle() -> None:
    """A claim whose job failed says so; one whose job was never queued is queued again, as the person who asked."""
    for row in all_rows("""SELECT c.id, c.version, c.claimant, j.status, c.updated_at < now() - interval '1 hour' AS old
                           FROM di.evidence_cases c LEFT JOIN LATERAL (SELECT status FROM ops.jobs WHERE kind=:k
                              AND payload->>'case'=c.id ORDER BY created_at DESC LIMIT 1) j ON true
                           WHERE c.state='checking' AND c.deleted_at IS NULL
                           AND c.updated_at < now() - interval '1 minute'""", {"k": JOB}):
        if row["status"] == "failed" or (row["old"] and row["status"] is None):
            with engine().begin() as conn:
                fail(conn, row["id"])
        elif row["status"] is None:
            with acting_as(actor_for_person(row["claimant"])):
                queue(row["id"])


# -- withdrawing -------------------------------------------------------------------------------------------
def withdraw(conn, actor: Actor, case_id: str, version: int | None) -> dict:
    """Its author takes back an undecided claim."""
    row = cases.fetch(actor, case_id, conn, lock=True)
    if row["kind"] != "claim" or row["claimant"] != actor.id:
        raise DataError("not_owner", "Only who started a claim check can withdraw it.")
    cases.ensure_open(row)
    if version is not None:
        check_version(row, version)
    return lifecycle.soft_delete(conn, "claim", case_id, row["version"], lambda r: {"id": r["id"]})


def restore(conn, actor: Actor, case_id: str) -> None:
    row = lifecycle.fetch(conn, "claim", case_id, include_deleted=True)
    if row is None or row["kind"] != "claim" or row["claimant"] != actor.id:
        raise DataError("not_found", "No such claim.")
    lifecycle.restore(conn, "claim", case_id)


register_job(JOB, run, persist)
