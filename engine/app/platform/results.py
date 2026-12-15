"""The stored-results rule (docs/ARCHITECTURE.md section 4): an answer, query result, brief or
export records the scope it was computed under, and is shown only to a reader whose current
scope covers it.

The scope is recorded by the database: every state transaction carries the actor's grants
(app.db `_stamp_actor`) and migration 014's trigger writes them to `computed_scope` on insert,
for ops.queries, app.messages, app.briefs, app.insights, app.exports and app.report_revisions.
A module with its own stored results adds a `computed_scope text` column and the same trigger
(`di.stamp_scope()`), or writes `stamp()` itself.
"""

from __future__ import annotations

from app.platform.actor import Actor, covers, current_actor, scope_from_setting
from app.platform.errors import DataError


def stamp(actor: Actor | None = None) -> str:
    """The value to store in `computed_scope` for something computed now."""
    return (actor or current_actor()).grants_setting


def visible(stored_scope: str | None, actor: Actor | None = None) -> bool:
    """Whether a reader may see a result computed under `stored_scope`. A result with no
    recorded scope is treated as computed at the group: only a group-wide reader sees it."""
    reader = (actor or current_actor()).scope
    stored = "*" if stored_scope in (None, "") else scope_from_setting(stored_scope)
    return covers(reader, stored)


def require_visible(row: dict | None, actor: Actor | None = None,
                    column: str = "computed_scope") -> dict:
    """Answer the row, or not_found when there is none, or out_of_scope when the reader's scope
    no longer covers the scope it was computed under."""
    if row is None:
        raise DataError("not_found")
    if not visible(row.get(column), actor):
        raise DataError("out_of_scope",
                        "This was worked out with access you no longer hold. Ask again.")
    return row


def drop_scope(row: dict, column: str = "computed_scope") -> dict:
    """The row without the recorded scope, for answers that should not show it."""
    return {k: v for k, v in row.items() if k != column}
