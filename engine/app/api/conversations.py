from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, Header
from pydantic import Field
from sqlalchemy import text

from app.ai import AzureModels
from app.claims import ClaimPlan, recheck
from app.contracts import ConversationCreate, Filters, MessageCreate, StrictModel
from app.db import all_rows, engine, one
from app.errors import ServiceError
from app.identity import current_user
from app.jobs import submit
from app.platform import results
from app.platform.access import signed_in
from app.platform.routes import declare

router = APIRouter(tags=["ask"])
Idempotency = Annotated[str | None, Header(alias="Idempotency-Key", max_length=128)]


def own_conversation(identifier):
    row = one(
        "SELECT * FROM app.conversations WHERE id=:id AND user_id=:u", {"id": identifier, "u": current_user()}
    )
    if not row:
        raise ServiceError("not_found", "Conversation not found.", 404)
    return row


@router.post("/conversations", status_code=201)
def create_conversation(body: ConversationCreate):
    with engine().begin() as conn:
        row = (
            conn.execute(
                text(
                    "INSERT INTO app.conversations(user_id,assistant_type,title) VALUES(:u,:a,:t) RETURNING *"
                ),
                {"u": current_user(), "a": body.assistant_type, "t": body.title},
            )
            .mappings()
            .one()
        )
    return dict(row)


@router.get("/conversations")
def conversations():
    return {
        "conversations": all_rows(
            """SELECT * FROM app.conversations WHERE user_id=:u AND room_id IS NULL
               ORDER BY created_at DESC LIMIT 100""",
            {"u": current_user()},
        )
    }


@router.get("/conversations/{conversation_id}")
def conversation(conversation_id: UUID):
    row = own_conversation(conversation_id)
    messages = all_rows(
        """SELECT m.id,m.question,m.response,m.created_at,m.computed_scope,m.computed_reads,
        j.id AS job_id,j.status,j.error
        FROM app.messages m LEFT JOIN ops.jobs j ON j.payload->>'message_id'=m.id::text
        WHERE m.conversation_id=:id ORDER BY m.created_at""",
        {"id": conversation_id},
    )
    shown = []
    for message in messages:
        message = dict(message)
        if message["response"] is not None and not results.row_visible(message):
            # Worked out with access the reader no longer holds: the question stays, the
            # answer is hidden until it is asked again.
            message["response"] = None
            message["hidden"] = "out_of_scope"
        shown.append(results.drop_scope(message))
    return dict(row, messages=shown)


@router.delete("/conversations/{conversation_id}")
def delete_conversation(conversation_id: UUID):
    """Delete this user's chat and fence any unfinished work; saved reports remain."""
    with engine().begin() as conn:
        conn.execute(
            text("SELECT pg_advisory_xact_lock(hashtext(:key))"),
            {"key": f"conversation:{conversation_id}"},
        )
        row = one(
            "SELECT id FROM app.conversations WHERE id=:id AND user_id=:u FOR UPDATE",
            {"id": conversation_id, "u": current_user()},
            conn,
        )
        if not row:
            raise ServiceError("not_found", "Conversation not found.", 404)
        params = {"c": str(conversation_id), "u": current_user()}
        # Lock jobs first: a worker must finish its transaction before deletion,
        # or find its lease gone and discard its result afterwards.
        conn.execute(
            text(
                "SELECT id FROM ops.jobs WHERE user_id=:u AND payload->>'conversation_id'=:c FOR UPDATE"
            ),
            params,
        )
        # Saved reports may still refer to this query evidence after the chat is
        # removed. Retain the evidence but detach it from the deleted job.
        conn.execute(
            text(
                "UPDATE ops.queries SET job_id=NULL WHERE job_id IN (SELECT id FROM ops.jobs WHERE user_id=:u AND payload->>'conversation_id'=:c)"
            ),
            params,
        )
        conn.execute(
            text(
                "DELETE FROM ops.job_events WHERE job_id IN (SELECT id FROM ops.jobs WHERE user_id=:u AND payload->>'conversation_id'=:c)"
            ),
            params,
        )
        conn.execute(
            text("DELETE FROM ops.jobs WHERE user_id=:u AND payload->>'conversation_id'=:c"), params
        )
        conn.execute(
            text(
                "UPDATE app.reports SET conversation_id=NULL WHERE conversation_id=CAST(:c AS uuid) AND user_id=:u"
            ),
            params,
        )
        conn.execute(
            text("DELETE FROM app.messages WHERE conversation_id=CAST(:c AS uuid)"), params
        )
        conn.execute(
            text("DELETE FROM app.conversations WHERE id=CAST(:c AS uuid) AND user_id=:u"), params
        )
    return {"deleted": True}


@router.post("/conversations/{conversation_id}/messages", status_code=202)
def post_message(conversation_id: UUID, body: MessageCreate, idempotency_key: Idempotency = None):
    conv = own_conversation(conversation_id)
    AzureModels().require_chat()

    def initialize(conn):
        conn.execute(
            text("SELECT pg_advisory_xact_lock(hashtext(:key))"),
            {"key": f"conversation:{conversation_id}"},
        )
        if not one(
            "SELECT id FROM app.conversations WHERE id=:id AND user_id=:u FOR UPDATE",
            {"id": conversation_id, "u": current_user()},
            conn,
        ):
            raise ServiceError("not_found", "Conversation not found.", 404)
        identifier = uuid4()
        conn.execute(
            text("INSERT INTO app.messages(id,conversation_id,question) VALUES(:id,:c,:q)"),
            {"id": identifier, "c": conversation_id, "q": body.question},
        )
        return {"message_id": str(identifier)}

    values = body.model_dump(mode="json")
    if conv.get("room_id"):
        # A room's side panel starts from the room's filters; the request may narrow them.
        room = one("SELECT filters FROM app.rooms WHERE id=:id", {"id": conv["room_id"]})
        chosen = {k: v for k, v in values["filters"].items() if v is not None}
        values["filters"] = {**((room or {}).get("filters") or {}), **chosen}
    return submit(
        "chat",
        dict(values, conversation_id=str(conversation_id), assistant_type=conv["assistant_type"]),
        idempotency_key,
        initialize,
    )


@router.get("/messages/{message_id}")
def get_message(message_id: UUID):
    row = one(
        """SELECT m.*,j.id AS job_id,j.status,j.error FROM app.messages m
        JOIN app.conversations c ON c.id=m.conversation_id
        LEFT JOIN ops.jobs j ON j.payload->>'message_id'=m.id::text
        WHERE m.id=:id AND c.user_id=:u""",
        {"id": message_id, "u": current_user()},
    )
    if not row:
        raise ServiceError("not_found", "Message not found.", 404)
    if row["response"] is not None:
        results.require_visible(row)
    return results.drop_scope(row)


class ClaimRecheck(StrictModel):
    plan: ClaimPlan
    filters: Filters = Field(default_factory=Filters)


@router.post("/claims/recheck")
def recheck_claim(body: ClaimRecheck):
    """The same claim tested on every load, oldest first. Code only, so no model is needed:
    a verdict that changes between loads shows when the evidence changed."""
    if not body.plan.assertions:
        raise ServiceError("invalid_request", "The claim has no testable assertions.", 422)
    filters = {k: v for k, v in body.filters.model_dump(mode="json").items() if v is not None}
    return recheck(body.plan, filters)


# What each route needs (app/platform/access.py). A route missing here fails at import.
declare(router, {
    ("POST", "/conversations"): signed_in(),
    ("GET", "/conversations"): signed_in(),
    ("GET", "/conversations/{conversation_id}"): signed_in(),
    ("DELETE", "/conversations/{conversation_id}"): signed_in(),
    ("POST", "/conversations/{conversation_id}/messages"): signed_in(),
    ("GET", "/messages/{message_id}"): signed_in(),
    ("POST", "/claims/recheck"): signed_in(),
})
