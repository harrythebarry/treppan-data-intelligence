"""What the integration API needs from Brain: the wiring surface.

Brain implements this once over its own services (people, organisation, task engine, notifications, TAI's search,
meetings); devbrain implements it over local storage. Methods are async so Brain's adapter can put its sync DB work
in `run_in_threadpool`. Raise the exceptions of `integration_api.errors`; return the schemas.

"As the person" (`acting`): Brain does it with that person's own rights, exactly as if they had clicked in Brain -
the task engine call is made as them (`acting_person`), the search uses the rule that decides whether they may open
each item. The router has already checked that `acting` is a known, active person.
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from .schemas import (
    ContextSearchOut,
    ContextSearchRequest,
    FactOut,
    FactRequest,
    MeetingSeriesOut,
    MeetingStatementsOut,
    MemberOut,
    NotificationOut,
    NotificationRequest,
    OrgOut,
    PersonOut,
    PositionsOut,
    TaskCreateRequest,
    TaskOut,
    TaskPageOut,
)


@runtime_checkable
class BrainServices(Protocol):
    name: str  # "brain" or "devbrain", reported by GET /meta

    async def people(self, ids: list[str]) -> list[PersonOut]:
        """The people with these ids that exist (unknown ids are left out)."""
        ...

    async def search_people(self, query: str, limit: int) -> list[PersonOut]:
        """People whose name or title matches, best first, at most `limit`. Hidden people are never returned."""
        ...

    async def org(self) -> OrgOut: ...

    async def positions(self, person_id: str) -> PositionsOut | None:
        """Where the person holds roles, and their permission strings. None for nobody Brain knows."""
        ...

    async def project_members(self, acting: str, project_id: str) -> list[MemberOut]:
        """The project's members, as `acting` may see them. NotFound / Forbidden otherwise."""
        ...

    async def create_task(self, acting: str, body: TaskCreateRequest, idempotency_key: str) -> tuple[TaskOut, bool]:
        """Create the task as `acting`. The same key with the same body returns the first task and False; the same
        key with a different body raises Conflict('idempotency_mismatch')."""
        ...

    async def tasks(self, ids: list[str], link_ids: list[str], cursor: str | None, limit: int) -> TaskPageOut:
        """Tasks by id or by link id, deleted ones included (`deleted: true`), in a stable order."""
        ...

    async def add_fact(self, task_id: str, fact: FactRequest) -> FactOut:
        """Record a fact and derive the task's data state. A repeated fact id changes nothing (applied False)."""
        ...

    async def add_watcher(self, acting: str, task_id: str, person_id: str) -> TaskOut:
        """Add a watcher as `acting` (Raise task's Watch). Adding someone already watching changes nothing."""
        ...

    async def deliver(self, event: NotificationRequest) -> NotificationOut:
        """Deliver through Brain's notification service, inside the daily bundle when `bundle`. A repeated id is
        ignored (`duplicate: true`)."""
        ...

    async def context_search(self, acting: str, query: ContextSearchRequest) -> ContextSearchOut: ...

    async def meeting_series(self, acting: str, project_id: str | None) -> list[MeetingSeriesOut]: ...

    async def meeting_statements(self, acting: str, meeting_id: str) -> MeetingStatementsOut: ...
