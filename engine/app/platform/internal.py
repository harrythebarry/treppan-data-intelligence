"""Routes for Brain's service under `/internal/v1` (service token, aud data-engine-internal).

    GET  /internal/v1/health          the engine is up and its database answers
    GET  /internal/v1/routes          the route list with each route's access (for the forwarder)
    POST /internal/v1/outbox:claim    {"limit"?, "leaseSeconds"?} -> {"items": [event, ...]}
    POST /internal/v1/outbox:ack      {"ids": [...]} -> {"acknowledged": n}
"""

from __future__ import annotations

from fastapi import APIRouter, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import text

from app.platform import outbox
from app.platform.access import internal
from app.platform.routes import declare, route_list

router = APIRouter(tags=["internal"])


class Claim(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)
    limit: int = Field(50, ge=1, le=500)
    lease_seconds: int = Field(60, ge=5, le=600, alias="leaseSeconds")


class Ack(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ids: list[str] = Field(min_length=1, max_length=500)


@router.get("/health")
def health():
    from app.db import engine

    with engine().connect() as conn:
        conn.execute(text("SELECT 1"))
    return {"status": "ok"}


@router.get("/routes")
def routes(request: Request):
    """Every person route with what it needs. Internal and public routes are not forwarded."""
    rows = [r for r in route_list(request.app)
            if r["access"] not in (None, "internal", "public")
            and r["path"].startswith(("/api/data/v1/", "/api/v1/"))]
    return {"items": rows}


@router.post("/outbox:claim")
def claim(body: Claim):
    from app.db import engine

    with engine().begin() as conn:
        return {"items": outbox.claim(conn, body.limit, body.lease_seconds)}


@router.post("/outbox:ack")
def acknowledge(body: Ack):
    from app.db import engine

    with engine().begin() as conn:
        return {"acknowledged": outbox.ack(conn, body.ids)}


declare(router, {
    ("GET", "/health"): internal(),
    ("GET", "/routes"): internal(),
    ("POST", "/outbox:claim"): internal(),
    ("POST", "/outbox:ack"): internal(),
})
