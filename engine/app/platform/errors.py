"""Errors as `application/problem+json` with the app's codes (docs/ARCHITECTURE.md section 5).

`DataError` is a `ServiceError`, so code shared by both APIs raises one thing: under
`/api/data/v1` and `/internal/v1` it answers problem+json; under `/api/v1` it keeps that API's
own `{"error": {"code", "message"}}` shape.
"""

from __future__ import annotations

from typing import Any

from fastapi.responses import JSONResponse

from app.errors import ServiceError

# The app's DataErrorCode list (web/src/features/data/errors.ts), less `network`.
STATUS = {
    "out_of_scope": 403,
    "needs_reason": 422,
    "has_decision": 409,
    "last_page": 409,
    "is_record": 409,
    "version_conflict": 409,
    "not_owner": 403,
    "figure_in_title": 422,
    "needs_target": 422,
    "needs_evidence": 422,
    "not_found": 404,
    "forbidden": 403,
    "unauthenticated": 401,
    "data_unavailable": 503,
    "invalid": 422,
}
TITLES = {
    "out_of_scope": "Outside your data access",
    "needs_reason": "A reason is needed",
    "has_decision": "It has a decision",
    "last_page": "A board keeps one page",
    "is_record": "Records are never deleted",
    "version_conflict": "Someone changed it first",
    "not_owner": "Only the owner may do this",
    "figure_in_title": "Words that leave the engine carry no figures",
    "needs_target": "A target is needed",
    "needs_evidence": "Evidence is needed",
    "not_found": "Not found",
    "forbidden": "Not allowed",
    "unauthenticated": "Sign in to continue",
    "data_unavailable": "Data is unavailable",
    "invalid": "Check the input",
}
PROBLEM_PREFIXES = ("/api/data/v1", "/internal/v1")
# Codes the engine API raised before this kernel, mapped for problem+json answers.
LEGACY_CODES = {"unknown_persona": "unauthenticated", "invalid_request": "invalid",
                "data_not_ready": "data_unavailable", "database_unavailable": "data_unavailable",
                "idempotency_conflict": "invalid", "conflict": "version_conflict"}


class DataError(ServiceError):
    """An error with one of the app's codes. `current` carries the object on a conflict."""

    def __init__(self, code: str, detail: str | None = None, status: int | None = None,
                 current: Any = None, title: str | None = None):
        if code not in STATUS:
            raise ValueError(f"unknown error code {code!r}")
        self.title = title or TITLES[code]
        self.detail = detail or self.title
        self.current = current
        super().__init__(code, self.detail, status or STATUS[code])


def wants_problem(path: str) -> bool:
    return path.startswith(PROBLEM_PREFIXES)


def problem_body(code: str, detail: str, status: int, current: Any = None,
                 title: str | None = None, request_id: str | None = None) -> dict:
    code = code if code in STATUS else LEGACY_CODES.get(code, "invalid" if status < 500
                                                         else "data_unavailable")
    body = {"type": "about:blank", "code": code, "title": title or TITLES[code],
            "status": status, "detail": detail}
    if current is not None:
        body["current"] = current
    if request_id:
        body["requestId"] = request_id
    return body


def problem_response(code: str, detail: str, status: int, current: Any = None,
                     title: str | None = None, request_id: str | None = None,
                     headers: dict | None = None) -> JSONResponse:
    from fastapi.encoders import jsonable_encoder

    return JSONResponse(
        status_code=status, media_type="application/problem+json", headers=headers,
        content=jsonable_encoder(problem_body(code, detail, status, current, title, request_id)))


def legacy_response(code: str, message: str, status: int, request_id: str | None = None,
                    headers: dict | None = None) -> JSONResponse:
    return JSONResponse(status_code=status, headers=headers,
                        content={"error": {"code": code, "message": message},
                                 "request_id": request_id})


def error_response(path: str, error: ServiceError, request_id: str | None = None,
                   headers: dict | None = None) -> JSONResponse:
    """The answer for an error on this path, in the shape of the API it belongs to."""
    if wants_problem(path):
        return problem_response(error.code, getattr(error, "detail", error.message),
                                error.status_code, getattr(error, "current", None),
                                getattr(error, "title", None), request_id, headers)
    return legacy_response(error.code, error.message, error.status_code, request_id, headers)
