"""Work a module does on the clock. The worker calls `run_due()` about once a minute.

    from app.platform.schedule import register
    register("boards.sending", queue_due_sends)            # at import of the module's service
    register("lens.sweep", sweep, every=600)               # at most once in 600 seconds

The function takes no argument and runs as `system:schedule`. Keep it short: it looks up what is due and queues a
job or writes the outbox, and any figures are computed in the job, as the person who will read them. One worker at a
time runs a given name, but a name can run again after a restart, so what is due must be decided from the database
(a `last_sent_on`, a unique key), never from having been called.
"""

from __future__ import annotations

import json
import logging
import time
from collections.abc import Callable
from dataclasses import dataclass

from sqlalchemy import text

from app.platform.actor import acting_as, system_actor

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Scheduled:
    name: str
    run: Callable[[], object]
    every: int


_entries: dict[str, Scheduled] = {}
_last: dict[str, float] = {}


def register(name: str, run: Callable[[], object], every: int = 60) -> None:
    held = _entries.get(name)
    if held is not None and (held.run.__module__, held.run.__qualname__) != (run.__module__, run.__qualname__):
        raise ValueError(f"{name!r} is already scheduled")
    _entries[name] = Scheduled(name, run, every)


def run_due(now: float | None = None) -> dict[str, str]:
    """Run what is due. One entry failing never stops the others. Returns {name: ran|busy|failed}."""
    from app.db import engine

    now = time.monotonic() if now is None else now
    out: dict[str, str] = {}
    for entry in list(_entries.values()):
        if entry.name in _last and now - _last[entry.name] < entry.every:
            continue
        _last[entry.name] = now
        try:
            # The lock is held by this transaction alone; the function opens its own.
            with engine().begin() as conn:
                if not conn.execute(text("SELECT pg_try_advisory_xact_lock(hashtext(:k))"),
                                    {"k": f"schedule:{entry.name}"}).scalar():
                    out[entry.name] = "busy"
                    continue
                with acting_as(system_actor("system:schedule")):
                    entry.run()
            out[entry.name] = "ran"
        except Exception as error:
            out[entry.name] = "failed"
            logger.error(json.dumps({"event": "scheduled_work_failed", "name": entry.name,
                                     "error_type": type(error).__name__}))
    return out
