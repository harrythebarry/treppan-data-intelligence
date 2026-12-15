"""problem+json answers in the app's vocabulary (`web/src/features/data/errors.ts`, ARCHITECTURE section 5)."""

from __future__ import annotations

from fastapi.responses import JSONResponse

PROBLEM_JSON = "application/problem+json"


def problem(status: int, code: str, title: str, detail: str | None = None,
            headers: dict[str, str] | None = None) -> JSONResponse:
    body: dict[str, object] = {"type": "about:blank", "status": status, "code": code, "title": title}
    if detail:
        body["detail"] = detail
    return JSONResponse(body, status_code=status, media_type=PROBLEM_JSON, headers=headers)


def unavailable(detail: str = "The data engine did not answer. Try again shortly.") -> JSONResponse:
    return problem(503, "data_unavailable", "Data unavailable", detail, headers={"Retry-After": "5"})
