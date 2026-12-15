"""The engine's HTTP application.

Every request passes one boundary (`request_boundary`) before any route runs: the host and the
origin are checked, the body size is limited, and the caller is signed in. `/internal/v1/*`
takes Brain's service token; `/api/v1/*` and `/api/data/v1/*` take Brain's person token (and,
in AUTH_MODE=dev only, the development header). A route declared `public()` needs nothing; a
route with no declaration is refused. See docs/ARCHITECTURE.md sections 3 to 5.
"""

import json
import logging
import time
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app.api import (
    briefs_insights,
    conversations,
    core,
    dashboards_studio,
    export_routes,
    integrations,
    job_routes,
    lenses,
    report_routes,
    workspace,
)
from app.config import settings
from app.db import current_load
from app.errors import ServiceError
from app.modules import mount_modules
from app.platform import internal, metrics
from app.platform.actor import reset_actor, set_actor
from app.platform.audit import current_request_id, request_line
from app.platform.auth import authenticate, authenticate_internal
from app.platform.errors import DataError, error_response, problem_response, wants_problem
from app.platform.routes import match, undeclared

cfg = settings()
logging.basicConfig(level=getattr(logging, cfg.log_level, logging.INFO), format="%(message)s")
logger = logging.getLogger("syncra.api")
app = FastAPI(
    title="Treppan Data Intelligence engine",
    version="0.3.0",
    description="The data engine behind Fakhruddin Brain. Every figure is SQL-derived and "
                "traceable; every call is signed in by Brain.",
    docs_url=None if cfg.production else "/docs",
    redoc_url=None if cfg.production else "/redoc",
    openapi_url=None if cfg.production else "/openapi.json",
)
PERSON_PREFIXES = ("/api/v1/", "/api/data/v1/")
INTERNAL_PREFIX = "/internal/v1/"
BODY_METHODS = ("POST", "PUT", "PATCH", "DELETE")
MAX_BODY = 131072


def _refuse(request: Request, error: ServiceError, identifier: str) -> JSONResponse:
    path = request.url.path
    if error.code == "unknown_persona" and wants_problem(path):
        return problem_response("unauthenticated", "Unknown person.", 401,
                                request_id=identifier)
    return error_response(path, error, identifier)


def _sign_in(request: Request, route):
    """The actor for this request, or None for a public route. Raises on refusal."""
    path = request.url.path
    requirement = route.requirement if route is not None else None
    if requirement is not None and requirement.kind == "public":
        return None
    current = settings()
    if path.startswith(INTERNAL_PREFIX):
        return authenticate_internal(request.method, path, request.headers, current)
    if path.startswith(PERSON_PREFIXES):
        actor = authenticate(request.method, path, request.headers, request.cookies, current)
        if route is not None and requirement is None:
            raise DataError("forbidden", "This route declares no access.")
        return actor
    return None


@app.middleware("http")
async def request_boundary(request: Request, call_next):
    identifier = str(uuid4())
    request.state.request_id = identifier
    rid_token = current_request_id.set(identifier)
    load_token = current_load.begin()
    start = time.monotonic()
    seen = {"actor": None, "route": None}
    try:
        response = await _answer(request, call_next, identifier, seen)
        metrics.count_request(response.status_code)
        response.headers["X-Request-ID"] = identifier
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers.setdefault("Cache-Control", "no-store")
        logger.info(json.dumps(request_line(
            request.method, getattr(seen["route"], "path", "unmatched"), response.status_code,
            round((time.monotonic() - start) * 1000), identifier, seen["actor"],
            current_load.get())))
        return response
    finally:
        current_load.reset(load_token)
        current_request_id.reset(rid_token)


async def _answer(request: Request, call_next, identifier: str, seen: dict):
    path = request.url.path
    origin = request.headers.get("origin")
    if request.method in BODY_METHODS and origin and origin not in settings().cors_origins:
        return error_response(path, ServiceError(
            "origin_not_allowed", "Origin is not allowed.", 403), identifier)
    if request.method in ("POST", "PUT", "PATCH"):
        length = request.headers.get("content-length")
        if not length or not length.isdigit():
            return error_response(path, ServiceError(
                "length_required", "Send JSON with a Content-Length header.", 411), identifier)
        if int(length) > MAX_BODY:
            return error_response(path, ServiceError(
                "request_too_large", "Maximum request body is 128 KiB.", 413), identifier)
    if request.method in BODY_METHODS:
        body = await request.body()
        if len(body) > MAX_BODY:
            return error_response(path, ServiceError(
                "request_too_large", "Maximum request body is 128 KiB.", 413), identifier)
        request.state.body = body
    actor = None
    if request.method != "OPTIONS":
        seen["route"] = match(request.app, request.method, path)
        try:
            actor = _sign_in(request, seen["route"])
        except ServiceError as error:
            return _refuse(request, error, identifier)
    seen["actor"] = actor
    token = set_actor(actor)
    try:
        return await call_next(request)
    finally:
        reset_actor(token)


# Outermost last: the host is checked first, then CORS (so refusals carry CORS headers), then
# the boundary above.
app.add_middleware(
    CORSMiddleware,
    allow_origins=cfg.cors_origins,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
    allow_headers=["Authorization", "Content-Type", "Idempotency-Key", "If-Match",
                   "Last-Event-ID", "X-Data-Preview-As"]
    + (["X-Syncra-Persona"] if cfg.auth_mode == "dev" else []),
    expose_headers=["X-Request-ID", "Idempotent-Replayed"],
)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=cfg.allowed_hosts)


@app.exception_handler(ServiceError)
async def service_error(request, error):
    return error_response(request.url.path, error,
                          getattr(request.state, "request_id", None))


@app.exception_handler(RequestValidationError)
async def validation_error(request, error):
    if wants_problem(request.url.path):
        detail = "; ".join(
            f"{'.'.join(str(p) for p in e.get('loc', ()) if p != 'body')}: {e.get('msg')}"
            for e in error.errors()[:5])
        return problem_response("invalid", detail or "Check the input.", 422,
                                request_id=getattr(request.state, "request_id", None))
    # Never what was sent: FastAPI's own answer echoes it as `input`, and it can be a password.
    return JSONResponse({"detail": [{k: e[k] for k in ("type", "loc", "msg") if k in e}
                                    for e in error.errors()]}, 422)


@app.exception_handler(SQLAlchemyError)
async def database_error(request, error):
    identifier = getattr(request.state, "request_id", None)
    logger.error(json.dumps({"event": "database_error", "request_id": identifier,
                             "error_type": type(error).__name__}))
    return error_response(request.url.path, DataError(
        "data_unavailable", "Database operation failed; check local service readiness.")
        if wants_problem(request.url.path) else ServiceError(
        "database_unavailable", "Database operation failed; check local service readiness.",
        503), identifier)


@app.exception_handler(Exception)
async def unexpected_error(request, error):
    identifier = getattr(request.state, "request_id", None)
    logger.error(json.dumps({"event": "internal_error", "request_id": identifier,
                             "error_type": type(error).__name__}))
    if wants_problem(request.url.path):
        return problem_response("data_unavailable", "Unexpected engine error. Refer to the "
                                "request ID.", 500, request_id=identifier)
    return JSONResponse(status_code=500, content={
        "error": {"code": "internal_error",
                  "message": "Unexpected backend error. Refer to the request ID."},
        "request_id": identifier})


# Dashboards from a prompt use UUID paths and come after core's /dashboards/templates and
# /dashboards/standard/... routes.
for module in (core, workspace, conversations, report_routes, briefs_insights, job_routes,
               export_routes, integrations, lenses, dashboards_studio):
    app.include_router(module.router, prefix="/api/v1")
app.include_router(internal.router, prefix="/internal/v1")
app.include_router(metrics.router)
MODULES = mount_modules(app)

from app.brain.wiring import register_people_source  # noqa: E402

register_people_source()

_missing = undeclared(app)
if _missing:
    logger.error(json.dumps({"event": "routes_without_access", "routes": _missing}))
