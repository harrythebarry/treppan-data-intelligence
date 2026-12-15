"""Background jobs a module brings. The worker runs one with the access of the person who queued it.

    from app.platform.job_kinds import register_job
    register_job("board_design", design, persist=save)      # at import of the module's service

    app.jobs.submit("board_design", {"board_id": ...}, idempotency_key)

`run(payload, pub, job, model, emit)` answers a dict (the job's result). It reads figures through the usual functions,
which check the person's access; a job queued by a system actor is trusted, so queue as a person whenever a person will
read the result. `persist(conn, job, result)` runs in the transaction that marks the job succeeded, and only if the
job is still held, so whatever the job writes is written once. It may answer a changed result.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

ENGINE_KINDS = frozenset({"chat", "report", "report_revision", "dashboard", "dashboard_revision", "brief", "insight",
                          "export", "connection_sync", "lens_run"})


@dataclass(frozen=True)
class JobKind:
    run: Callable
    persist: Callable | None = None


_kinds: dict[str, JobKind] = {}


def register_job(kind: str, run: Callable, persist: Callable | None = None) -> None:
    held = _kinds.get(kind)
    if kind in ENGINE_KINDS or (held and (held.run.__module__, held.run.__qualname__)
                                != (run.__module__, run.__qualname__)):
        raise ValueError(f"job kind {kind!r} is taken")
    _kinds[kind] = JobKind(run, persist)


def job_kind(kind: str) -> JobKind | None:
    return _kinds.get(kind)
