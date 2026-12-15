"""Durable PostgreSQL jobs with idempotent submission and fenced worker completion."""

from uuid import UUID, uuid4

from sqlalchemy import text

from app.db import engine, json_param, json_safe, one, publication
from app.errors import ServiceError
from app.identity import current_user

TERMINAL = {"succeeded", "failed", "needs_clarification"}


def require_publication():
    pub = publication()
    if not pub:
        raise ServiceError(
            "data_not_ready",
            "Run the bootstrap/import command before using business endpoints.",
            503,
        )
    return pub


def job_publication(job):
    return publication(job["publication_id"])


def event(job_id, stage, detail=None, connection=None):
    query = text("INSERT INTO ops.job_events(job_id,stage,detail) VALUES(:j,:s,CAST(:d AS jsonb))")
    params = {"j": job_id, "s": stage, "d": json_param(detail or {})}
    if connection is not None:
        connection.execute(query, params)
    else:
        with engine().begin() as conn:
            conn.execute(query, params)


def submit(kind, payload, idempotency_key=None, initialize=None, pinned_pub=None):
    original = json_safe(payload)
    with engine().begin() as conn:
        if idempotency_key:
            conn.execute(
                text("SELECT pg_advisory_xact_lock(hashtext(:k))"),
                {"k": f"{current_user()}:{kind}:{idempotency_key}"},
            )
            existing = one(
                "SELECT * FROM ops.jobs WHERE user_id=:u AND kind=:k AND idempotency_key=:i",
                {"u": current_user(), "k": kind, "i": idempotency_key},
                conn,
            )
            if existing:
                if existing["payload"].get("_request") != original:
                    raise ServiceError(
                        "idempotency_conflict",
                        "This idempotency key belongs to a different request.",
                        409,
                    )
                return accepted(existing)
        pub = pinned_pub or require_publication()
        final_payload = dict(original, _request=original)
        if initialize:
            final_payload.update(initialize(conn))
        job_id = uuid4()
        conn.execute(
            text("""INSERT INTO ops.jobs(id,user_id,kind,publication_id,payload,idempotency_key)
            VALUES(:id,:u,:k,:p,CAST(:payload AS jsonb),:i)"""),
            {
                "id": job_id,
                "u": current_user(),
                "k": kind,
                "p": pub["id"],
                "payload": json_param(final_payload),
                "i": idempotency_key,
            },
        )
        event(job_id, "queued", connection=conn)
        return accepted({"id": job_id, "kind": kind, "status": "queued", "payload": final_payload})


def accepted(job):
    return {
        "job_id": str(job["id"]),
        "kind": job["kind"],
        "status": job["status"],
        "status_url": f"/api/v1/jobs/{job['id']}",
        "events_url": f"/api/v1/jobs/{job['id']}/events",
        "resources": {
            k: str(v)
            for k, v in job["payload"].items()
            if k in ("message_id", "report_id", "export_id", "conversation_id", "dashboard_id")
        },
    }


def get_job(job_id):
    try:
        job_id = str(UUID(str(job_id)))
    except ValueError:
        raise ServiceError("not_found", "Job not found.", 404) from None
    row = one("SELECT * FROM ops.jobs WHERE id=:id AND user_id=:u", {"id": job_id, "u": current_user()})
    if not row:
        raise ServiceError("not_found", "Job not found.", 404)
    return row


def claim():
    """The next job to run. People's requests come before lens runs, which watch each load
    in the background; jobs on one conversation, report, dashboard or lens run in order."""
    token = uuid4()
    with engine().begin() as conn:
        # Reclaim dead workers; attempts are bounded even across process restarts.
        expired = (
            conn.execute(
                text("""UPDATE ops.jobs SET status='failed',
            error='{"code":"retry_exhausted","message":"Worker lease expired after the retry budget."}'::jsonb,
            updated_at=now() WHERE status IN ('running','retrying') AND lease_until<now() AND attempts>=3
            RETURNING id""")
            )
            .scalars()
            .all()
        )
        for job_id in expired:
            event(job_id, "failed", connection=conn)
        row = conn.execute(
            text("""SELECT id FROM ops.jobs candidate
            WHERE (status='queued' OR (status IN ('running','retrying') AND lease_until<now()))
              AND attempts<3
              AND NOT EXISTS (SELECT 1 FROM ops.jobs other
                  WHERE other.id<>candidate.id AND other.status='running' AND other.lease_until>=now()
                    AND COALESCE(other.payload->>'conversation_id',other.payload->>'report_id',
                             other.payload->>'dashboard_id',other.payload->>'lens_id')=
                        COALESCE(candidate.payload->>'conversation_id',candidate.payload->>'report_id',
                             candidate.payload->>'dashboard_id',candidate.payload->>'lens_id'))
              AND NOT EXISTS (SELECT 1 FROM ops.jobs prior
                  WHERE COALESCE(prior.payload->>'conversation_id',prior.payload->>'report_id',
                             prior.payload->>'dashboard_id',prior.payload->>'lens_id')=
                        COALESCE(candidate.payload->>'conversation_id',candidate.payload->>'report_id',
                             candidate.payload->>'dashboard_id',candidate.payload->>'lens_id')
                    AND prior.status IN ('queued','running','retrying')
                    AND (prior.created_at,prior.id)<(candidate.created_at,candidate.id))
              ORDER BY (kind='lens_run'),created_at,id FOR UPDATE SKIP LOCKED LIMIT 1""")
        ).scalar_one_or_none()
        if row is None:
            return None
        job = dict(
            conn.execute(
                text("""UPDATE ops.jobs SET status='running',attempts=attempts+1,
            lease_token=:t,lease_until=now()+interval '45 seconds',updated_at=now()
            WHERE id=:id RETURNING *"""),
                {"id": row, "t": token},
            )
            .mappings()
            .one()
        )
        event(row, "running", {"attempt": job["attempts"]}, conn)
        return job


def heartbeat(job):
    with engine().begin() as conn:
        return (
            conn.execute(
                text("""UPDATE ops.jobs SET lease_until=now()+interval '45 seconds',updated_at=now()
            WHERE id=:id AND lease_token=:t AND status='running'"""),
                {"id": job["id"], "t": job["lease_token"]},
            ).rowcount
            == 1
        )


def finish(job, result=None, error=None, persist=None, retry=False):
    """All visible resource writes and job completion share the current lease transaction."""
    with engine().begin() as conn:
        # Match chat submission/deletion lock order before locking the job.
        # A report produced by a chat may insert a conversation foreign key;
        # deletion must not hold that row while waiting on this worker's job.
        if conversation_id := job.get("payload", {}).get("conversation_id"):
            conn.execute(
                text("SELECT pg_advisory_xact_lock(hashtext(:key))"),
                {"key": f"conversation:{conversation_id}"},
            )
        current = one("SELECT * FROM ops.jobs WHERE id=:id FOR UPDATE", {"id": job["id"]}, conn)
        if (
            not current
            or current["lease_token"] != job["lease_token"]
            or current["status"] != "running"
        ):
            return False
        if error:
            status = "retrying" if retry and job["attempts"] < 3 else "failed"
            conn.execute(
                text("""UPDATE ops.jobs SET status=:s,error=CAST(:e AS jsonb),
                lease_until=now()+interval '3 seconds',updated_at=now() WHERE id=:id"""),
                {"s": status, "e": json_param(error), "id": job["id"]},
            )
            event(job["id"], status, error, conn)
            return True
        if persist:
            result = persist(conn, result)
        status = result.get("status", "succeeded")
        conn.execute(
            text("""UPDATE ops.jobs SET status=:s,result=CAST(:r AS jsonb),error=NULL,
            lease_until=NULL,updated_at=now() WHERE id=:id"""),
            {"s": status, "r": json_param(result), "id": job["id"]},
        )
        event(job["id"], status, connection=conn)
        return True


def retry_job(job_id):
    """Explicit user retry retains the original resources and pinned publication."""
    with engine().begin() as conn:
        job = one(
            "SELECT * FROM ops.jobs WHERE id=:id AND user_id=:u FOR UPDATE",
            {"id": job_id, "u": current_user()},
            conn,
        )
        if not job:
            raise ServiceError("not_found", "Job not found.", 404)
        if job["status"] in ("queued", "running", "retrying"):
            return accepted(job)
        if job["status"] != "failed":
            raise ServiceError("job_not_retryable", "Only a failed job can be retried.", 409)
        for kinds, key, noun in ((("report", "report_revision"), "report_id", "report"),
                                 (("dashboard", "dashboard_revision"), "dashboard_id",
                                  "dashboard")):
            if job["kind"] not in kinds:
                continue
            resource = job["payload"].get(key)
            conn.execute(text("SELECT pg_advisory_xact_lock(hashtext(:r))"), {"r": resource})
            if one(
                f"""SELECT id FROM ops.jobs WHERE kind IN {kinds} AND id<>:id
                AND payload->>'{key}'=:r AND user_id=:u AND (created_at,id)>(:created,:id)
                AND status IN ('queued','running','retrying','succeeded','needs_clarification')
                LIMIT 1""",
                {"id": job_id, "r": resource, "u": current_user(), "created": job["created_at"]},
                conn,
            ):
                raise ServiceError(
                    "later_turn_exists",
                    f"A later {noun} request exists. Continue the latest {noun} instead.",
                    409,
                )
        if job["kind"] == "chat" and one(
            """SELECT id FROM ops.jobs WHERE id<>:id
            AND payload->>'conversation_id'=:c AND created_at>:created
            AND status IN ('running','succeeded','needs_clarification') LIMIT 1""",
            {"id": job_id, "c": job["payload"]["conversation_id"], "created": job["created_at"]},
            conn,
        ):
            raise ServiceError(
                "later_turn_exists",
                "A later conversation turn has started. Send a new message instead of rewriting an earlier turn.",
                409,
            )
        conn.execute(
            text("""UPDATE ops.jobs SET status='queued',attempts=0,error=NULL,
            lease_token=NULL,lease_until=NULL,updated_at=now() WHERE id=:id"""),
            {"id": job_id},
        )
        event(job_id, "retry_requested", connection=conn)
        return accepted(dict(job, status="queued"))
