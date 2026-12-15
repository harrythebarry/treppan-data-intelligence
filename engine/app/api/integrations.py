"""The data-integration portal: connections to source systems, their tests, syncs, mapping to
the extract contract and schedules. Only the Data Administrator persona may use it.

Secrets go in encrypted and never come back: a connection lists which secret fields are set.
"""

from typing import Literal
from uuid import UUID, uuid4

from fastapi import APIRouter
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app import connectors
from app.db import all_rows, engine, json_param, one
from app.errors import ServiceError
from app.identity import current_user
from app.jobs import submit
from app.platform import audit
from app.platform.access import part
from app.platform.routes import declare

router = APIRouter(tags=["data integration"])
Schedule = Literal["manual", "hourly", "daily", "weekly"]
TIME = r"^([01]\d|2[0-3]):[0-5]\d$"


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Mapping(Strict):
    dataset: str = Field(max_length=40)
    source: str | None = Field(None, max_length=300)
    columns: dict[str, str] = Field(default_factory=dict)


class ConnectionIn(Strict):
    name: str = Field(min_length=1, max_length=80)
    connector: str = Field(max_length=40)
    settings: dict[str, str | int | None] = Field(default_factory=dict)
    secrets: dict[str, str] = Field(default_factory=dict)
    datasets: list[Mapping] = Field(default_factory=list, max_length=30)
    schedule: Schedule = "manual"
    schedule_time: str = Field("06:00", pattern=TIME)
    enabled: bool = True


class ConnectionPatch(Strict):
    name: str | None = Field(None, min_length=1, max_length=80)
    settings: dict[str, str | int | None] | None = None
    secrets: dict[str, str] = Field(default_factory=dict)
    clear_secrets: list[str] = Field(default_factory=list)
    datasets: list[Mapping] | None = None
    schedule: Schedule | None = None
    schedule_time: str | None = Field(None, pattern=TIME)
    enabled: bool | None = None


def stored_row(conn, connection_id):
    return one("SELECT * FROM ops.connections WHERE id=:id", {"id": connection_id}, conn)


def require_admin():
    """Connections need the `sources` part (Brain's data.connections:manage); the route
    declarations check it too."""
    from app.platform.actor import current_actor

    if not current_actor().has("sources"):
        raise ServiceError("forbidden", "Only the Data Administrator manages connections. "
                                        "Choose Data Administrator in the profile menu.", 403)


PUBLIC = ("id", "name", "connector", "settings", "secret_fields", "datasets", "schedule",
          "schedule_time", "enabled", "status", "status_detail", "last_tested_at",
          "last_run_at", "next_run_at", "created_by", "created_at", "updated_at")


def public(row):
    spec = connectors.CONNECTORS.get(row["connector"], {})
    return {**{k: row[k] for k in PUBLIC}, "connector_name": spec.get("name"),
            "vendor": spec.get("vendor"), "group": spec.get("group"),
            "syncs": spec.get("syncs", False)}


def audited(row):
    """What the audit keeps of a connection: which secrets are set, never their values."""
    return {k: row[k] for k in ("name", "connector", "settings", "secret_fields", "datasets",
                                "schedule", "schedule_time", "enabled")}


def secret_names(connector):
    return {f["name"] for f in connectors.CONNECTORS[connector]["fields"] if f["secret"]}


@router.get("/integrations/connectors")
def connector_catalogue():
    require_admin()
    from app.config import settings

    return {"connectors": connectors.catalogue(), "groups": connectors.GROUPS,
            "contract": connectors.contract(),
            "secrets_ready": bool(settings().integration_secret_key.get_secret_value())}


@router.get("/integrations/connections")
def list_connections():
    require_admin()
    rows = all_rows("SELECT * FROM ops.connections ORDER BY name")
    runs = {str(r["connection_id"]): r for r in all_rows(
        """SELECT DISTINCT ON (connection_id) connection_id,kind,status,summary,started_at,
                  finished_at FROM ops.connection_runs ORDER BY connection_id,started_at DESC""")}
    items = [dict(public(r), last_run=runs.get(str(r["id"]))) for r in rows]
    upcoming = [i["next_run_at"] for i in items if i["next_run_at"] and i["enabled"]]
    return {"connections": items, "summary": {
        "total": len(items), "healthy": sum(i["status"] == "ok" for i in items),
        "attention": sum(i["status"] in ("failed", "unreachable", "attention") for i in items),
        "untested": sum(i["status"] == "new" for i in items),
        "next_run_at": min(upcoming) if upcoming else None}}


@router.post("/integrations/connections", status_code=201)
def create_connection(body: ConnectionIn):
    require_admin()
    values = connectors.check_settings(body.connector, body.settings, body.secrets)
    datasets = connectors.check_datasets([d.model_dump() for d in body.datasets])
    identifier = uuid4()
    try:
        with engine().begin() as conn:
            conn.execute(
                text("""INSERT INTO ops.connections(id,name,connector,settings,secrets,
                        secret_fields,datasets,schedule,schedule_time,enabled,next_run_at,
                        created_by) VALUES(:id,:n,:c,CAST(:s AS jsonb),:x,CAST(:f AS jsonb),
                        CAST(:d AS jsonb),:sch,:t,:e,:next,:u)"""),
                {"id": identifier, "n": body.name.strip(), "c": body.connector,
                 "s": json_param(values), "x": connectors.seal(body.secrets),
                 "f": json_param(sorted(k for k, v in body.secrets.items() if v)),
                 "d": json_param(datasets), "sch": body.schedule, "t": body.schedule_time,
                 "e": body.enabled,
                 "next": connectors.next_run(body.schedule, body.schedule_time)
                 if body.enabled else None, "u": current_user()})
            audit.record(conn, "connection.created", "connection", identifier,
                         after=audited(stored_row(conn, identifier)))
    except IntegrityError:
        raise ServiceError("duplicate_name", "A connection with that name exists.", 409)
    return public(connectors.load_connection(identifier))


@router.get("/integrations/connections/{connection_id}")
def get_connection(connection_id: UUID):
    require_admin()
    row = connectors.load_connection(connection_id)
    runs = all_rows("""SELECT id,kind,trigger,status,summary,detail,batch_ids,job_id,started_by,
                              started_at,finished_at FROM ops.connection_runs
                       WHERE connection_id=:c ORDER BY started_at DESC LIMIT 25""",
                    {"c": connection_id})
    return dict(public(row), runs=runs)


@router.patch("/integrations/connections/{connection_id}")
def update_connection(connection_id: UUID, body: ConnectionPatch):
    require_admin()
    row = connectors.load_connection(connection_id)
    stored = connectors.unseal(row["secrets"]) if row["secrets"] else {}
    for name in body.clear_secrets:
        if name not in secret_names(row["connector"]):
            raise ServiceError("invalid_settings", f"{name} is not a secret of this connector.",
                               422)
        stored.pop(name, None)
    stored.update({k: v for k, v in body.secrets.items() if v})
    values = connectors.check_settings(
        row["connector"], row["settings"] if body.settings is None else body.settings,
        {k: v for k, v in body.secrets.items() if v}, stored)
    datasets = row["datasets"] if body.datasets is None else connectors.check_datasets(
        [d.model_dump() for d in body.datasets])
    schedule = body.schedule or row["schedule"]
    at = body.schedule_time or row["schedule_time"]
    enabled = row["enabled"] if body.enabled is None else body.enabled
    try:
        with engine().begin() as conn:
            conn.execute(
                text("""UPDATE ops.connections SET name=:n,settings=CAST(:s AS jsonb),secrets=:x,
                        secret_fields=CAST(:f AS jsonb),datasets=CAST(:d AS jsonb),schedule=:sch,
                        schedule_time=:t,enabled=:e,next_run_at=:next,updated_at=now()
                        WHERE id=:id"""),
                {"id": connection_id, "n": (body.name or row["name"]).strip(),
                 "s": json_param(values), "x": connectors.seal(stored),
                 "f": json_param(sorted(stored)), "d": json_param(datasets), "sch": schedule,
                 "t": at, "e": enabled,
                 "next": connectors.next_run(schedule, at) if enabled else None})
            sent = sorted({*(k for k, v in body.secrets.items() if v), *body.clear_secrets})
            audit.record(conn, "connection.updated", "connection", connection_id,
                         before=audited(row), after=dict(audited(stored_row(conn, connection_id)),
                                                         secrets_changed=sent))
    except IntegrityError:
        raise ServiceError("duplicate_name", "A connection with that name exists.", 409)
    return public(connectors.load_connection(connection_id))


@router.delete("/integrations/connections/{connection_id}", status_code=204)
def delete_connection(connection_id: UUID):
    require_admin()
    row = connectors.load_connection(connection_id)
    with engine().begin() as conn:
        audit.record(conn, "connection.deleted", "connection", connection_id, before=audited(row))
        conn.execute(text("DELETE FROM ops.connections WHERE id=:id"), {"id": connection_id})
    return Response(status_code=204)


@router.post("/integrations/connections/{connection_id}/test")
def test_connection(connection_id: UUID):
    """Reach the system and sign in where the connector can; recorded as a run."""
    require_admin()
    return connectors.run_test(connection_id)


@router.post("/integrations/connections/{connection_id}/sync", status_code=202)
def sync_connection(connection_id: UUID):
    """Collect and import what is new, as a background job with progress."""
    require_admin()
    row = connectors.load_connection(connection_id)
    spec = connectors.CONNECTORS[row["connector"]]
    if not spec["syncs"]:
        raise ServiceError("sync_unavailable", f"{spec['name']} syncs need network access from "
                           "this server and an extract mapping its owner has signed off. Test "
                           "the connection and complete the mapping here.", 409)
    if not row["enabled"]:
        raise ServiceError("connection_disabled", "Enable the connection before a sync.", 409)

    def initialize(conn):
        conn.execute(text("SELECT pg_advisory_xact_lock(hashtext(:c))"),
                     {"c": f"sync:{connection_id}"})
        if one("""SELECT id FROM ops.jobs WHERE kind='connection_sync'
                  AND payload->>'connection_id'=:c AND status IN ('queued','running','retrying')
                  LIMIT 1""", {"c": str(connection_id)}, conn):
            raise ServiceError("sync_running", "A sync of this connection is already running.",
                               409)
        return {}

    return submit("connection_sync", {"connection_id": str(connection_id),
                                      "trigger": "manual"}, initialize=initialize)


# What each route needs (app/platform/access.py). A route missing here fails at import.
declare(router, {
    ("GET", "/integrations/connectors"): part("sources"),
    ("GET", "/integrations/connections"): part("sources"),
    ("POST", "/integrations/connections"): part("sources"),
    ("GET", "/integrations/connections/{connection_id}"): part("sources"),
    ("PATCH", "/integrations/connections/{connection_id}"): part("sources"),
    ("DELETE", "/integrations/connections/{connection_id}"): part("sources"),
    ("POST", "/integrations/connections/{connection_id}/test"): part("sources"),
    ("POST", "/integrations/connections/{connection_id}/sync"): part("sources"),
})
