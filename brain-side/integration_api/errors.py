"""Domain exceptions a `BrainServices` implementation raises; the router maps each to its status and code."""

from __future__ import annotations


class IntegrationError(Exception):
    status = 400
    code = "invalid"

    def __init__(self, message: str, code: str | None = None) -> None:
        super().__init__(message)
        self.message = message
        if code:
            self.code = code


class NotFound(IntegrationError):
    status, code = 404, "not_found"


class Forbidden(IntegrationError):
    """The acting person may not do this (Brain's own rule said no)."""

    status, code = 403, "forbidden"


class Conflict(IntegrationError):
    """For example an idempotency key reused with a different body (`idempotency_mismatch`)."""

    status, code = 409, "conflict"


class Invalid(IntegrationError):
    status, code = 422, "invalid"
