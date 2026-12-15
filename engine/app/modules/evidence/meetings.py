"""What a meeting said about a tracked figure, against the data. Checked by somebody who may read the meeting, at most
five statements at a time. The verdict is kept by the meeting's and the statement's ids; the statement is read from Brain
each time, as whoever is looking, and never stored. What was found is worded as a difference, with its dates and its
tolerance: nobody is told they were wrong. It shows here only, never in minutes or in a search."""

from __future__ import annotations

import logging
from collections.abc import Mapping

from sqlalchemy import text

from app.brain import BrainError, BrainUnavailable, MeetingStatements, brain
from app.claims import OPERATORS, show
from app.db import all_rows, one
from app.errors import ModelUnavailable, ServiceError
from app.jobs import submit
from app.modules.figures import service as figures
from app.platform import audit, results
from app.platform.actor import Actor, current_actor
from app.platform.errors import DataError
from app.platform.job_kinds import register_job

from . import claims

logger = logging.getLogger(__name__)
JOB, MOST = "evidence_meeting", 5
TOLERANCE = {"%": "A gap within half a percentage point counts as the same."}
OTHER_TOLERANCE = "A gap within two percent of the figure counts as the same."


def read(actor: Actor, meeting_id: str) -> MeetingStatements:
    try:
        return brain().meeting_statements(actor.id, meeting_id)
    except BrainUnavailable as error:
        raise DataError("data_unavailable", "Brain did not answer. Try again in a moment.") from error
    except BrainError as error:
        raise DataError("not_found", "No such meeting, or it is outside your access.") from error


def followed(actor: Actor) -> list[str]:
    """The figures somebody follows: a live task or an active lens is on them, and this person sees them."""
    rows = all_rows("""SELECT kpi FROM di.tasks_links WHERE status='linked' AND deleted_at IS NULL AND brain_status<>'cancelled'
                       UNION SELECT kpi FROM di.lens_lenses WHERE status='active' AND deleted_at IS NULL ORDER BY kpi""")
    known = figures._model(figures.active_load()).measures
    return [r["kpi"] for r in rows if r["kpi"] in known and figures.sees(actor, r["kpi"])]


def working(actor: Actor, meeting_id: str) -> bool:
    return one("""SELECT 1 AS x FROM ops.jobs WHERE kind=:k AND user_id=:u AND payload->>'meeting'=:m
                  AND status IN ('queued','running')""", {"k": JOB, "u": actor.id, "m": meeting_id}) is not None


def listed(actor: Actor, meeting_id: str) -> dict:
    """The meeting's statements this person may read, with what a check found where their access covers it."""
    meeting = read(actor, meeting_id)
    found: dict[str, dict] = {}
    for row in all_rows("SELECT * FROM di.evidence_meeting_claims WHERE meeting_id=:m ORDER BY at DESC", {"m": meeting_id}):
        if row["statement_id"] not in found or not results.row_visible(found[row["statement_id"]], actor):
            found[row["statement_id"]] = row
    model, items, hidden = figures._model(figures.active_load()), [], 0
    for s in meeting.statements:
        row = found.get(s.id)
        item = {"id": s.id, "speaker": s.speaker_name, "text": s.text}
        if row and results.row_visible(row, actor):
            item |= {"verdict": row["verdict"], "difference": row["difference"], "kpi": row["kpi"], "checked": row["at"],
                     "label": (model.measures.get(row["kpi"]) or {"label": row["kpi"]})["label"]}
        elif row:
            hidden += 1
        items.append(item)
    return {"meeting": meeting_id, "title": meeting.title, "at": meeting.at, "items": items, "hiddenCount": hidden,
            "checking": working(actor, meeting_id)}


def ask(actor: Actor, meeting_id: str, key: str) -> None:
    """Queue a check of a meeting's statements, as this person."""
    meeting = read(actor, meeting_id)
    if not followed(actor):
        raise DataError("invalid", "No figure you see is tracked by a task or a lens, so there is nothing to check against.")
    if not meeting.statements:
        raise DataError("invalid", "The meeting has no statements to check.")
    if not working(actor, meeting_id):
        submit(JOB, {"meeting": meeting_id}, f"{meeting_id}:{key}")


def difference(found: Mapping, unit: str) -> str:
    """What the meeting said beside what the data says, in our words."""
    out = []
    for a in found["assertions"]:
        by = {f["role"]: f["value"] for f in a["figures"]}
        if a["kind"] == "level" and by.get("actual") is not None and by.get("claimed") is not None:
            held = {"supported": "The data agrees", "contradicted": "The data differs"}.get(a["verdict"], "The data says")
            out.append(f"{held}: {show(by['actual'], unit)}, beside {OPERATORS[a['operator']]} {show(by['claimed'], unit)} "
                       "said in the meeting.")
        else:
            out.append(a["finding"])
    return " ".join(out)


def run(payload, pub, job, model, emit) -> dict:
    actor, meeting = current_actor(), None
    meeting = read(actor, payload["meeting"])
    wanted, kept, unread = followed(actor), [], 0
    sm = figures._model(pub)
    emit("gathering_evidence")
    for s in meeting.statements:
        if len(kept) >= MOST:
            break
        try:
            if (hit := about(s.text, wanted, sm, pub, model)) is None:
                continue
            plan, slice_, kpi = hit
            found, result = claims.evaluate(actor, pub, plan, slice_, kpi, str(job["id"]))
        except ModelUnavailable:
            unread += 1
            continue
        except (ServiceError, DataError) as error:
            if getattr(error, "code", "") in ("model_rate_limit", "model_timeout") and job.get("attempts", 1) < 3:
                raise
            logger.info("statement_not_checked %s", getattr(error, "code", ""))
            unread += 1
            continue
        unit = sm.measure_unit(kpi)
        for a, item in zip(found["assertions"], plan.assertions, strict=True):
            a["operator"] = item.operator
        said = f"said on {meeting.at:%-d %b %Y}, " if meeting.at else ""
        words = (f"{difference(found, unit)} {sm.measures[kpi]['label']}, {result['slice']}, {said}checked on the load of "
                 f"{pub['as_of']:%-d %b %Y}. {TOLERANCE.get(unit, OTHER_TOLERANCE)}")
        kept.append({"statement": s.id, "kpi": kpi, "verdict": result["verdict"], "difference": words,
                     "scope": result["computed_scope"], "reads": result["computed_reads"], "publication": str(pub["id"])})
    return {"meeting": meeting.meeting_id, "found": kept, "unread": unread}


def about(words: str, wanted: list[str], sm, pub, model):
    """(plan, slice, kpi) when a statement is about a followed figure. Code reads it where it can; else the model does,
    and only a plan that stays on followed figures is used."""
    said = set(figures.fold(words).split())
    named = [k for k in wanted if set(figures.fold(sm.measures[k]["label"]).split()) - claims.FILLER <= said]
    plain = [(*hit, k) for k in named if (hit := claims.read_plainly(words, k, pub))]
    if len(plain) == 1:
        return plain[0]
    plan = claims.restate(model, words, pub)
    measures = {m for a in plan.assertions for m in (a.measure, a.other_measure) if m}
    if not plan.testable or not measures or not measures <= set(wanted):
        return None
    return plan, figures.GROUP, plan.assertions[0].measure


def persist(conn, job, result: dict) -> dict:
    for f in result["found"]:
        conn.execute(text("""INSERT INTO di.evidence_meeting_claims(meeting_id,statement_id,checked_by,kpi,verdict,difference,
                                publication_id,computed_scope,computed_reads)
                             VALUES(:m,:s,:by,:k,:v,:d,:p,:c,CAST(:r AS jsonb))
                             ON CONFLICT (meeting_id,statement_id,checked_by) DO UPDATE SET kpi=EXCLUDED.kpi,
                                verdict=EXCLUDED.verdict, difference=EXCLUDED.difference, at=now(),
                                publication_id=EXCLUDED.publication_id, computed_scope=EXCLUDED.computed_scope,
                                computed_reads=EXCLUDED.computed_reads"""),
                     {"m": result["meeting"], "s": f["statement"], "by": job["user_id"], "k": f["kpi"], "v": f["verdict"],
                      "d": f["difference"], "p": f["publication"], "c": f["scope"], "r": f["reads"]})
    audit.record(conn, "meeting.checked", "meeting", result["meeting"], after={"statements": len(result["found"])})
    return {"meeting": result["meeting"], "checked": len(result["found"]), "unread": result["unread"]}


register_job(JOB, run, persist)
