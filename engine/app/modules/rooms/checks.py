"""A statement in a message checked against the data. The model says only what the statement claims, as assertions the KPI
compiler can test (app/claims.plan_claim); code tests each one, decides the verdict and writes the sentence that says what
was found. No figure comes from the model, and the model's own restatement is not shown.

The check runs as the message's author, cut to the room's place, so what it found rests on rows every member covers; a
statement that reaches into another domain records it, and a member who does not see that domain is not told what was found.
A verdict releases a held message. When the data cannot decide, the message stays held and says why.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Iterable, Mapping

from sqlalchemy import text

from app.claims import Evaluator, plan_claim
from app.db import all_rows, engine, json_param
from app.errors import ModelUnavailable, ServiceError
from app.jobs import submit
from app.modules.figures import service as figures
from app.platform import audit
from app.platform.actor import (
    Actor,
    current_actor,
    current_reads,
    grants_setting,
    intersect,
    reset_actor,
    scope_from_setting,
    set_actor,
)
from app.platform.errors import DataError
from app.platform.job_kinds import register_job
from app.platform.outbox import has_figure
from app.workflows import catalogue, dimension_list, period_list, rules_of, value_names

from . import gate

logger = logging.getLogger(__name__)
KIND = "room_claim"
DECIDED = ("supported", "partly_supported", "contradicted", "explained")
NO_MODEL = "Checking a claim needs the language model, which is not set up here. Attach evidence instead."
FAILED = "The check did not finish. Try again, or attach evidence."
CANNOT = "The data cannot decide this statement. Attach evidence, or say it with a figure and a period."
ELSEWHERE = "The statement needs figures outside this room’s data. Attach evidence instead."


def model_ready() -> None:
    from app.ai import AzureModels

    try:
        AzureModels().require_chat()
    except ModelUnavailable as error:
        raise DataError("data_unavailable", NO_MODEL) from error


# -- asking ------------------------------------------------------------------------------------------
def ask(conn, actor: Actor, message: Mapping) -> None:
    """Queue a check of a message's words, unless the same words are being checked or were decided."""
    last = latest([message["id"]], conn).get(message["id"])
    if last and last["words"] == message["text"] and (
            last["state"] == "checking" or (last["state"] == "done" and (last["result"] or {}).get("verdict") in DECIDED)):
        return
    conn.execute(text("INSERT INTO di.rooms_checks(message_id,words,asked_by) VALUES(:m,:w,:a)"),
                 {"m": message["id"], "w": message["text"], "a": actor.id})
    audit.record(conn, "claim.check_asked", "message", message["id"], after={"room": message["room_id"]})


def queue(message_id: str) -> None:
    """Hand a waiting check to the worker, as the person who asked. Asked again, it is the same job."""
    for row in all_rows("SELECT id FROM di.rooms_checks WHERE message_id=:m AND state='checking' AND job_id IS NULL",
                        {"m": message_id}):
        try:
            job = submit(KIND, {"check": row["id"]}, row["id"])
        except ServiceError as error:
            raise DataError("data_unavailable", "The check could not be started. Try again in a moment.") from error
        with engine().begin() as conn:
            conn.execute(text("UPDATE di.rooms_checks SET job_id=:j WHERE id=:c"), {"j": job["job_id"], "c": row["id"]})


def drop(conn, message_id: str) -> None:
    """The words changed: what was found was about the words before."""
    conn.execute(text("UPDATE di.rooms_checks SET state='dropped' WHERE message_id=:m AND state<>'dropped'"), {"m": message_id})


# -- the job -----------------------------------------------------------------------------------------
def run(payload, pub, job, model, emit) -> dict:
    actor = current_actor()
    with engine().connect() as conn:
        check = conn.execute(text("""SELECT c.*, m.room_id FROM di.rooms_checks c JOIN di.rooms_messages m ON m.id=c.message_id
                                     WHERE c.id=:c"""), {"c": payload["check"]}).mappings().first()
        if check is None or check["state"] != "checking":
            return {"check": payload["check"], "dropped": True}
        try:
            room = gate.room(conn, actor, check["room_id"], change=True)
        except DataError as error:
            return {"check": check["id"], "failed": error.message}
    place = scope_from_setting(room["place"])
    page = figures.locate(pub, room["slice"])[1]
    # Read as the author, and only the room's place: what is found is then something its members cover.
    token = set_actor(actor if place == "*" else actor.with_scope(intersect(actor.scope, place)))
    try:
        sm = figures._model(pub)
        emit("planning_claim")
        plan = plan_claim(model, check["words"], pub, page, [], [], catalogue(sm), dimension_list(sm), period_list(pub),
                          value_names(pub), rules_of(sm))
        emit("gathering_evidence")
        found = Evaluator(pub, page, str(job["id"])).evaluate(plan)
        reads = {d: grants_setting(rows) for d, rows in sorted(current_reads().items())}
    except ServiceError as error:
        if error.code in ("model_rate_limit", "model_timeout") and job.get("attempts", 1) < 3:
            raise
        logger.info(json.dumps({"event": "room_claim_not_checked", "code": error.code}))
        return {"check": check["id"], "failed": ELSEWHERE if error.code == "out_of_scope" else
                NO_MODEL if isinstance(error, ModelUnavailable) else FAILED}
    finally:
        reset_actor(token)
    findings = [{"verdict": a["verdict"], "label": a["verdict_label"], "text": a["finding"]}
                for a in found["assertions"] if a.get("finding")]
    said = [c for c in found["caveats"] if c != plan.reason]
    # The model's reason for not testing a statement is its own words: shown only when they state no figure.
    why = plan.reason if plan.reason and not has_figure(plan.reason) else None
    return {"check": check["id"], "verdict": found["verdict"], "label": found["verdict_label"], "findings": findings,
            "caveats": said, "why": why, "reads": reads, "publication": str(pub["id"])}


def persist(conn, job, result: dict) -> None:
    """Keep what was found, and release the message when the data decided. Written only if the words are still the ones
    that were checked and the room is still open."""
    from . import thread

    row = conn.execute(text("""SELECT c.*, m.room_id FROM di.rooms_checks c JOIN di.rooms_messages m ON m.id=c.message_id
                               WHERE c.id=:c"""), {"c": result["check"]}).mappings().first()
    if row is None or result.get("dropped"):
        return
    room = gate.row(conn, row["room_id"], lock=True)
    message = conn.execute(text("SELECT * FROM di.rooms_messages WHERE id=:m FOR UPDATE"),
                           {"m": row["message_id"]}).mappings().one()
    state = conn.execute(text("SELECT state FROM di.rooms_checks WHERE id=:c"), {"c": row["id"]}).scalar_one()
    if state != "checking":
        return
    if message["deleted_at"] or message["text"] != row["words"] or room["state"] in gate.CLOSED or room["deleted_at"]:
        conn.execute(text("UPDATE di.rooms_checks SET state='dropped' WHERE id=:c"), {"c": row["id"]})
        return
    if "failed" in result:
        conn.execute(text("UPDATE di.rooms_checks SET state='failed', error=:e, finished_at=now() WHERE id=:c"),
                     {"e": result["failed"], "c": row["id"]})
    else:
        kept = {k: result[k] for k in ("verdict", "label", "findings", "caveats", "why")}
        conn.execute(text("""UPDATE di.rooms_checks SET state='done', result=CAST(:r AS jsonb), reads=CAST(:d AS jsonb),
                               publication_id=:p, finished_at=now() WHERE id=:c"""),
                     {"r": json_param(kept), "d": json.dumps(result["reads"]), "p": result["publication"], "c": row["id"]})
        if result["verdict"] in DECIDED:
            thread.release(conn, message["id"], gate.merge(message["reads"], result["reads"]))
        audit.record(conn, "claim.checked", "message", message["id"],
                     after={"room": row["room_id"], "verdict": result["verdict"]})
    gate.touch(conn, row["room_id"])


def give_up() -> int:
    """A check whose job failed or was never queued says so, instead of checking for ever. Run on the clock."""
    with engine().begin() as conn:
        rows = conn.execute(text("""UPDATE di.rooms_checks c SET state='failed', error=:e, finished_at=now()
            FROM di.rooms_messages m WHERE m.id=c.message_id AND c.state='checking' AND (
                (c.job_id IS NULL AND c.at < now() - interval '2 minutes')
                OR EXISTS (SELECT 1 FROM ops.jobs j WHERE j.id=c.job_id AND j.status='failed'))
            RETURNING m.room_id"""), {"e": FAILED}).scalars().all()
        for room_id in set(rows):
            gate.touch(conn, room_id)
    return len(rows)


# -- reading -----------------------------------------------------------------------------------------
def latest(message_ids: Iterable[str], conn=None) -> dict[str, dict]:
    return {r["message_id"]: dict(r) for r in all_rows(
        """SELECT DISTINCT ON (message_id) * FROM di.rooms_checks WHERE message_id = ANY(:ids) AND state<>'dropped'
           ORDER BY message_id, n DESC""", {"ids": list(message_ids)}, conn)}


def show(actor: Actor, check: Mapping, mine: bool) -> dict | None:
    """A check as a reader may have it: what was found only to somebody who covers what it was found from."""
    if check["state"] == "checking":
        return {"state": "checking"}
    if check["state"] == "failed":
        return {"state": "failed", "why": check["error"]} if mine else None
    if not gate.covered(actor, check["reads"]):
        return {"state": "done", "hidden": True}
    r = check["result"]
    out = {"state": "done", "verdict": r["verdict"], "label": r["label"], "findings": r["findings"],
           "caveats": r["caveats"], "at": check["finished_at"]}
    if r["verdict"] not in DECIDED:
        out["why"] = r["why"] or CANNOT
    try:
        out["load"] = figures.present_load(figures.active_load(str(check["publication_id"])))
    except DataError:
        pass
    return out


register_job(KIND, run, persist)
