"""The stored-results rule (docs/ARCHITECTURE.md section 4): an answer, query result, brief or
export records the domains it read and the scope it was computed under, and is shown only to a
reader whose current levels and scope cover both.

Both are recorded by the database on every write of ops.queries, app.messages, app.briefs,
app.insights, app.exports, app.report_revisions and a job's result: every state transaction carries the actor's
grants and the domains read since the request or job began (app.db `_stamp_actor`), and the
triggers of migrations 014 and 015 write them to `computed_scope` and `computed_reads`. A module with its own stored results adds both columns and triggers, or writes `stamp()` and
`stamp_reads()` itself.
"""

from __future__ import annotations

import json
from collections.abc import Mapping

from app.platform.actor import (
    DOMAINS,
    Actor,
    Scope,
    covers,
    current_actor,
    current_reads,
    grants_setting,
    scope_from_setting,
)
from app.platform.errors import DataError

NO_LONGER = "This was worked out with access you no longer hold. Ask again."


def stamp(actor: Actor | None = None) -> str:
    """The value to store in `computed_scope` for something computed now."""
    return (actor or current_actor()).grants_setting


def stamp_reads(reads: Mapping[str, Scope] | None = None) -> str:
    """The value to store in `computed_reads`: {domain: the grants it was read with}, as JSON.
    With none given, everything read since this request or job began."""
    reads = current_reads() if reads is None else reads
    return json.dumps({d: grants_setting(s) for d, s in sorted(reads.items())})


def _reads(stored) -> dict[str, Scope]:
    """Stored reads as scopes. Nothing recorded is read as every domain at the group."""
    if stored is None:
        return {d: "*" for d in DOMAINS}
    if isinstance(stored, str):
        stored = json.loads(stored)
    return {d: scope_from_setting(s) for d, s in stored.items()}


def visible(stored_scope: str | None, actor: Actor | None = None, *, reads=None,
            minimum: str = "view") -> bool:
    """Whether a reader may see a result computed under `stored_scope` from the domains in
    `reads` (the row's `computed_reads`). Anything not recorded counts as the most it could be:
    the group, and every domain. `minimum` is 'export' for a file that leaves the app."""
    reader = actor or current_actor()
    if reader.kind == "system":
        return True
    stored = "*" if stored_scope in (None, "") else scope_from_setting(stored_scope)
    return covers(reader.scope, stored) and all(
        d in DOMAINS and covers(reader.scope_for(d, minimum), rows)
        for d, rows in _reads(reads).items())


def row_visible(row: Mapping, actor: Actor | None = None, *, minimum: str = "view") -> bool:
    """`visible` for a stored row that carries both columns."""
    return visible(row.get("computed_scope"), actor, reads=row.get("computed_reads"),
                   minimum=minimum)


def require_visible(row: dict | None, actor: Actor | None = None,
                    column: str = "computed_scope", *, minimum: str = "view") -> dict:
    """Answer the row, or not_found when there is none, or out_of_scope when the reader's levels
    or scope no longer cover what it was computed from."""
    if row is None:
        raise DataError("not_found")
    if not visible(row.get(column), actor, reads=row.get("computed_reads"), minimum=minimum):
        raise DataError("out_of_scope", NO_LONGER)
    return row


def cut_job(row: Mapping) -> dict:
    """A job as its person may see it now: one whose result was worked out with access they no
    longer hold keeps its state and loses its result."""
    row = dict(row)
    if row.get("result") is not None and not row_visible(row):
        row.update(result=None, hidden="out_of_scope")
    return drop_scope(row)


def drop_scope(row: dict, column: str = "computed_scope") -> dict:
    """The row without what was recorded, for answers that should not show it."""
    return {k: v for k, v in row.items() if k not in (column, "computed_reads")}
