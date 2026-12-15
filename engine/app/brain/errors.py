"""What the Brain client raises. Brain's errors are `{"detail": {"code", "message"}}`; the code is kept."""

from __future__ import annotations


class BrainError(Exception):
    """Brain answered, and said no."""

    def __init__(self, status: int, code: str, message: str = "") -> None:
        super().__init__(f"{status} {code}: {message}" if message else f"{status} {code}")
        self.status = status
        self.code = code
        self.message = message


class BrainNotFound(BrainError):
    pass


class BrainForbidden(BrainError):
    """The person Brain was asked to act as may not do this, by Brain's own rules."""


class BrainConflict(BrainError):
    """For example an idempotency key reused with a different body (`idempotency_mismatch`)."""


class BrainInvalid(BrainError):
    """Includes `figure_in_title`: a title or notification text that holds a figure."""


class BrainUnavailable(Exception):
    """Brain could not be reached or kept failing after the retries; or the client is not configured."""


def error_for(status: int, code: str, message: str) -> BrainError:
    kind = {404: BrainNotFound, 403: BrainForbidden, 409: BrainConflict, 422: BrainInvalid}.get(status, BrainError)
    return kind(status, code, message)
