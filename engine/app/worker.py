"""Separate worker process; durable queue and leases replace in-memory background tasks."""

import json
import logging
import signal
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

from sqlalchemy import text

from app.ai import AzureModels
from app.config import settings
from app.db import all_rows, engine, json_param, one
from app.errors import ServiceError
from app.jobs import claim, event, finish, heartbeat, job_publication
from app.platform import results
from app.platform.job_kinds import job_kind
from app.workflows import (
    conversation_history,
    past_turns,
    run_analysis,
    run_brief,
    run_dashboard,
    run_insight,
)

logger = logging.getLogger("syncra.worker")
STOP = threading.Event()


def save_report(conn, job, result):
    payload = job["payload"]
    report_id = payload.get("report_id")
    if not report_id:
        report_id = uuid4()
        conn.execute(
            text("INSERT INTO app.reports(id,user_id,title,conversation_id) VALUES(:id,:u,:t,:c)"),
            {
                "id": report_id,
                "u": job["user_id"],
                "t": result.get("title", "Report"),
                "c": payload.get("conversation_id"),
            },
        )
    conn.execute(text("SELECT pg_advisory_xact_lock(hashtext(:r))"), {"r": str(report_id)})
    revision = conn.execute(
        text("SELECT COALESCE(MAX(revision),0)+1 FROM app.report_revisions WHERE report_id=:id"),
        {"id": report_id},
    ).scalar_one()
    revision_id = uuid4()
    result = dict(
        result, report_id=str(report_id), report_revision_id=str(revision_id), revision=revision
    )
    conn.execute(
        text("""INSERT INTO app.report_revisions(id,report_id,revision,publication_id,question,template_id,spec)
        VALUES(:id,:r,:n,:p,:q,:t,CAST(:s AS jsonb))"""),
        {
            "id": revision_id,
            "r": report_id,
            "n": revision,
            "p": job["publication_id"],
            "q": payload["question"],
            "t": payload.get("template_id") or "custom",
            "s": json_param(result),
        },
    )
    conn.execute(
        text("UPDATE app.reports SET title=:t WHERE id=:id"),
        {"id": report_id, "t": result.get("title", "Report")},
    )
    return result


def save_dashboard(conn, job, result):
    """An immutable revision. Revisions of one dashboard are serialised by its lock."""
    dashboard_id = job["payload"]["dashboard_id"]
    conn.execute(text("SELECT pg_advisory_xact_lock(hashtext(:d))"), {"d": dashboard_id})
    dashboard = one("SELECT * FROM app.dashboards WHERE id=:id FOR UPDATE", {"id": dashboard_id},
                    conn)
    if not dashboard:
        raise ServiceError("not_found", "The dashboard was deleted.", 404)
    previous = one("""SELECT revision,spec FROM app.dashboard_revisions WHERE dashboard_id=:d
                      ORDER BY revision DESC LIMIT 1""", {"d": dashboard_id}, conn)
    revision = (previous or {}).get("revision", 0) + 1
    revision_id = uuid4()
    conn.execute(
        text("""INSERT INTO app.dashboard_revisions
                (id,dashboard_id,revision,publication_id,instruction,spec,notes,filters)
                VALUES(:id,:d,:n,:p,:i,CAST(:s AS jsonb),CAST(:notes AS jsonb),CAST(:f AS jsonb))"""),
        {"id": revision_id, "d": dashboard_id, "n": revision, "p": job["publication_id"],
         "i": job["payload"]["instruction"], "s": json_param(result["spec"]),
         "notes": json_param(result["notes"]), "f": json_param(result.get("filters", {}))})
    # A title the person chose is kept; one the model chose follows the specification.
    renamed = previous and dashboard["title"] != previous["spec"].get("title")
    conn.execute(text("UPDATE app.dashboards SET title=:t,updated_at=now() WHERE id=:id"),
                 {"id": dashboard_id,
                  "t": dashboard["title"] if renamed else result["title"][:100]})
    return dict(result, dashboard_id=str(dashboard_id), dashboard_revision_id=str(revision_id),
                revision=revision)


def persist_result(conn, job, result):
    payload, kind = job["payload"], job["kind"]
    if result.get("status", "succeeded") == "succeeded":
        if kind in ("report", "report_revision") or (
            kind == "chat" and result.get("type") == "report"
        ):
            result = save_report(conn, job, result)
        elif kind == "brief":
            day = payload["day"]
            conn.execute(
                text("SELECT pg_advisory_xact_lock(hashtext(:key))"),
                {"key": f"brief:{day}:{job['publication_id']}"},
            )
            revision = conn.execute(
                text("""SELECT COALESCE(MAX(revision),0)+1 FROM app.briefs
                WHERE user_id=:u AND day=:d AND publication_id=:p"""),
                {"u": job["user_id"], "d": day, "p": job["publication_id"]},
            ).scalar_one()
            identifier = uuid4()
            result = dict(result, brief_id=str(identifier), day=day, revision=revision)
            conn.execute(
                text("""INSERT INTO app.briefs(id,user_id,day,publication_id,revision,content)
                VALUES(:id,:u,:d,:p,:r,CAST(:c AS jsonb))"""),
                {
                    "id": identifier,
                    "u": job["user_id"],
                    "d": day,
                    "p": job["publication_id"],
                    "r": revision,
                    "c": json_param(result),
                },
            )
        elif kind in ("dashboard", "dashboard_revision"):
            result = save_dashboard(conn, job, result)
        elif kind == "insight":
            identifier = uuid4()
            result = dict(result, insight_id=str(identifier))
            conn.execute(
                text("""INSERT INTO app.insights(id,user_id,publication_id,target_type,target_id,content)
                VALUES(:id,:u,:p,:t,:target,CAST(:c AS jsonb))"""),
                {
                    "id": identifier,
                    "u": job["user_id"],
                    "p": job["publication_id"],
                    "t": payload["target_type"],
                    "target": payload.get("target_id") or result.get("title") or "element",
                    "c": json_param(result),
                },
            )
        elif kind == "lens_run":
            from app.lenses import persist_lens_run

            result = persist_lens_run(conn, job, result)
        elif kind == "export":
            conn.execute(
                text("UPDATE app.exports SET relative_path=:path,content_sha256=:sha WHERE id=:id"),
                {
                    "id": payload["export_id"],
                    "path": result["relative_path"],
                    "sha": result["sha256"],
                },
            )
        elif (module_kind := job_kind(kind)) and module_kind.persist:
            result = module_kind.persist(conn, job, result) or result
    if kind == "chat":
        conn.execute(
            text("UPDATE app.messages SET response=CAST(:r AS jsonb) WHERE id=:id"),
            {"id": payload["message_id"], "r": json_param(result)},
        )
    return result


def handle(job, model=None):
    """Inject a deterministic test double only in tests; the running worker always uses AzureModels."""
    model = model or AzureModels()
    from app.identity import _current

    _current.set(job["user_id"])  # the job runs with the access of the person who asked
    done = threading.Event()

    def renew():
        while not done.wait(10):
            if not heartbeat(job):
                break

    renewal = threading.Thread(target=renew, daemon=True)
    renewal.start()

    def emit(stage, detail=None):
        # A retried or deleted job cannot publish stale answer sections.
        with engine().begin() as conn:
            current = one(
                "SELECT lease_token,status FROM ops.jobs WHERE id=:id FOR UPDATE",
                {"id": job["id"]},
                conn,
            )
            if (
                not current
                or current["lease_token"] != job["lease_token"]
                or current["status"] != "running"
            ):
                raise ServiceError("request_superseded", "This request is no longer active.", 409)
            return event(job["id"], stage, {**(detail or {}), "attempt": job["attempts"]}, conn)

    try:
        pub, kind, payload = job_publication(job), job["kind"], job["payload"]
        if kind == "chat":
            history = conversation_history(payload["conversation_id"], payload["message_id"])
            previous = one(
                """SELECT rr.spec FROM app.report_revisions rr JOIN app.reports r ON r.id=rr.report_id
                WHERE r.conversation_id=:id ORDER BY rr.created_at DESC LIMIT 1""",
                {"id": payload["conversation_id"]},
            )
            result = run_analysis(
                payload["question"],
                payload["assistant_type"],
                pub,
                payload.get("filters", {}),
                job["id"],
                model,
                emit,
                history,
                previous["spec"].get("report_plan") if previous else None,
                mode=payload.get("mode", "ask"),
            )
        elif kind in ("report", "report_revision"):
            turns = all_rows(
                """SELECT payload->>'question' AS question,result,computed_scope,computed_reads
                FROM ops.jobs
                WHERE kind IN ('report','report_revision') AND payload->>'report_id'=:r AND user_id=:u AND id<>:j
                AND status IN ('succeeded','needs_clarification')
                AND (created_at,id)<(:created,:j)
                ORDER BY created_at DESC,id DESC LIMIT 12""",
                {
                    "r": payload.get("report_id"),
                    "u": job["user_id"],
                    "j": job["id"],
                    "created": job["created_at"],
                },
            )
            history = past_turns(reversed(turns), "result")
            result = run_analysis(
                payload["question"],
                "reports",
                pub,
                payload.get("filters", {}),
                job["id"],
                model,
                emit,
                history=history,
                previous_report=payload.get("previous_report"),
                template_id=payload.get("template_id"),
            )
        elif kind in ("dashboard", "dashboard_revision"):
            previous = one(
                """SELECT spec FROM app.dashboard_revisions WHERE dashboard_id=:d
                   ORDER BY revision DESC LIMIT 1""", {"d": payload["dashboard_id"]})
            turns = all_rows(
                """SELECT payload->>'instruction' AS instruction FROM ops.jobs
                   WHERE kind IN ('dashboard','dashboard_revision') AND id<>:j
                   AND payload->>'dashboard_id'=:d AND status='succeeded'
                   ORDER BY created_at DESC LIMIT 6""",
                {"d": payload["dashboard_id"], "j": job["id"]})
            result = run_dashboard(payload, pub, job["id"], model, emit,
                                   previous=previous["spec"] if previous else None,
                                   history=[t["instruction"] for t in reversed(turns)])
        elif kind == "brief":
            result = run_brief(pub, job["id"], model, emit, day=payload.get("day"))
        elif kind == "insight":
            result = run_insight(payload, pub, job["id"], model, emit)
        elif kind == "export":
            from app.platform.actor import current_actor
            from app.reports import covers_text, render_export

            record = one(
                "SELECT * FROM app.exports WHERE id=:id AND user_id=:u",
                {"id": payload["export_id"], "u": job["user_id"]},
            )
            if not record:
                raise ServiceError("not_found", "Export evidence was not found.", 404)
            results.require_visible(record, minimum="export")  # their access as it is now
            if record["brief_id"]:
                brief = one("SELECT * FROM app.briefs WHERE id=:id", {"id": record["brief_id"]})
                spec = dict(brief["content"], title=f"Finance brief, {brief['day']:%-d %b %Y}")
            elif record["dashboard_spec"] is not None:
                spec = record["dashboard_spec"]
            else:
                revision = one(
                    "SELECT spec FROM app.report_revisions WHERE id=:id",
                    {"id": record["report_revision_id"]},
                )
                spec = revision["spec"]
            fmt = payload.get("format", "pdf")
            if covers := covers_text(current_actor()):
                spec = dict(spec, provenance=dict(spec.get("provenance") or {}, covers=covers))
            emit("rendering_" + fmt)
            result = render_export(spec, payload["export_id"], job["lease_token"], fmt)
        elif kind == "connection_sync":
            from app.connectors import run_sync_job

            result = run_sync_job(payload, job["id"], emit)
        elif kind == "lens_run":
            from app.lenses import run_lens_job

            result = run_lens_job(payload, pub, job["id"], model, emit)
        elif module_kind := job_kind(kind):
            result = module_kind.run(payload, pub, job, model, emit)
        else:
            raise ServiceError("unknown_job", "Unsupported job kind.")
        result["model_usage"] = dict(model.usage, generation_calls=model.calls)
        finish(job, result=result, persist=lambda conn, value: persist_result(conn, job, value))
    except ServiceError as error:
        finish(
            job,
            error={"code": error.code, "message": error.message},
            retry=error.code in ("model_rate_limit", "model_timeout"),
        )
        logger.warning(
            json.dumps({"event": "job_failed", "job_id": str(job["id"]), "code": error.code,
                        "message": error.message})
        )
    except Exception as error:
        finish(
            job,
            error={
                "code": "internal_error",
                "message": "The job failed. Refer to its job ID when reviewing local logs.",
            },
        )
        logger.error(
            json.dumps(
                {
                    "event": "job_failed",
                    "job_id": str(job["id"]),
                    "error_type": type(error).__name__,
                }
            )
        )
    finally:
        done.set()
        renewal.join(timeout=1)


def prepare():
    """What the API does when it starts, for this process: load the modules and reach Brain for people."""
    from app.brain.wiring import register_people_source
    from app.modules import load_modules

    load_modules()
    register_people_source()


def main():
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    prepare()
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda *_: STOP.set())
    with ThreadPoolExecutor(max_workers=settings().max_concurrent_jobs) as executor:
        futures = set()
        scheduled = 0.0
        while not STOP.is_set():
            if time.monotonic() - scheduled > 60:
                scheduled = time.monotonic()
                try:
                    from app.connectors import queue_due

                    queue_due()  # scheduled syncs of the integration portal
                    from app.platform.lifecycle import housekeeping

                    housekeeping()  # the 30-day purge and old idempotency keys
                except Exception as error:
                    logger.error(json.dumps({"event": "schedule_failed",
                                             "error_type": type(error).__name__}))
                from app.platform.schedule import run_due

                run_due()  # what the modules registered; each entry fails on its own
            futures = {f for f in futures if not f.done()}
            if len(futures) < settings().max_concurrent_jobs:
                try:
                    job = claim()
                    if job:
                        futures.add(executor.submit(handle, job))
                except Exception as error:
                    logger.error(
                        json.dumps(
                            {"event": "worker_poll_failed", "error_type": type(error).__name__}
                        )
                    )
            STOP.wait(0.5)


if __name__ == "__main__":
    main()
