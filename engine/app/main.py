import json
import logging
import time
from uuid import uuid4

from fastapi import FastAPI, Request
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
from app.errors import ServiceError

logging.basicConfig(level=logging.INFO, format="%(message)s")
logger = logging.getLogger("syncra.api")
cfg = settings()
app = FastAPI(
    title="Treppan Finance on Syncra OS",
    version="0.2.0",
    description="Finance prototype on a sample ledger. Every figure is SQL-derived and traceable.",
)
app.add_middleware(
    TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1", "testserver", "api"]
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=cfg.cors_origins,
    allow_methods=["GET", "POST", "PATCH", "DELETE"],
    allow_headers=["Content-Type", "Idempotency-Key", "Last-Event-ID", "X-Syncra-Persona"],
    expose_headers=["X-Request-ID"],
)


@app.middleware("http")
async def request_boundary(request: Request, call_next):
    identifier = str(uuid4())
    request.state.request_id = identifier
    origin = request.headers.get("origin")
    allowed = cfg.cors_origins + ["http://localhost:8000", "http://127.0.0.1:8000"]
    if request.method in ("POST", "PATCH", "DELETE") and origin and origin not in allowed:
        return JSONResponse(
            status_code=403,
            content={
                "error": {"code": "origin_not_allowed", "message": "Origin is not allowed."},
                "request_id": identifier,
            },
        )
    # Local personas stand in for sign-on. The cookie also reaches event streams.
    chosen = request.headers.get("x-syncra-persona") or request.cookies.get("syncra_persona")
    try:
        from app.identity import set_user

        set_user(chosen)
    except ServiceError as error:
        return JSONResponse(
            status_code=error.status_code,
            content={"error": {"code": error.code, "message": error.message},
                     "request_id": identifier})
    except Exception:
        pass  # before the first load there are no personas; data endpoints report that
    if request.method in ("POST", "PATCH"):
        length = request.headers.get("content-length")
        if not length or not length.isdigit():
            return JSONResponse(
                status_code=411,
                content={
                    "error": {
                        "code": "length_required",
                        "message": "Send JSON with a Content-Length header.",
                    }
                },
            )
        if int(length) > 131072 or len(await request.body()) > 131072:
            return JSONResponse(
                status_code=413,
                content={
                    "error": {
                        "code": "request_too_large",
                        "message": "Maximum request body is 128 KiB.",
                    },
                    "request_id": identifier,
                },
            )
    start = time.monotonic()
    response = await call_next(request)
    response.headers["X-Request-ID"] = identifier
    response.headers["X-Content-Type-Options"] = "nosniff"
    logger.info(
        json.dumps(
            {
                "event": "request",
                "request_id": identifier,
                "method": request.method,
                "path": request.url.path,
                "status": response.status_code,
                "duration_ms": round((time.monotonic() - start) * 1000),
            }
        )
    )
    return response


@app.exception_handler(ServiceError)
async def service_error(request, error):
    return JSONResponse(
        status_code=error.status_code,
        content={
            "error": {"code": error.code, "message": error.message},
            "request_id": getattr(request.state, "request_id", None),
        },
    )


@app.exception_handler(SQLAlchemyError)
async def database_error(request, error):
    logger.error(
        json.dumps(
            {
                "event": "database_error",
                "request_id": getattr(request.state, "request_id", None),
                "error_type": type(error).__name__,
            }
        )
    )
    return JSONResponse(
        status_code=503,
        content={
            "error": {
                "code": "database_unavailable",
                "message": "Database operation failed; check local service readiness.",
            }
        },
    )


@app.exception_handler(Exception)
async def unexpected_error(request, error):
    logger.error(
        json.dumps(
            {
                "event": "internal_error",
                "request_id": getattr(request.state, "request_id", None),
                "error_type": type(error).__name__,
            }
        )
    )
    return JSONResponse(
        status_code=500,
        content={
            "error": {
                "code": "internal_error",
                "message": "Unexpected backend error. Refer to the request ID.",
            },
            "request_id": getattr(request.state, "request_id", None),
        },
    )


# Dashboards from a prompt use UUID paths and come after core's /dashboards/templates and
# /dashboards/standard/... routes.
for module in (core, workspace, conversations, report_routes, briefs_insights, job_routes,
               export_routes, integrations, lenses, dashboards_studio):
    app.include_router(module.router, prefix="/api/v1")
