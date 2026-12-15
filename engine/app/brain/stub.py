"""A hand-written Brain for tests: in memory, records every call, raises the client's real exceptions.

    from app.brain import use_brain
    from app.brain.stub import StubBrain

    with use_brain(StubBrain()) as stub:
        ...code that calls brain()...
        assert stub.calls_to("create_task")[0]["acting"] == "rania"

It keeps the contract's rules so a module's test fails where Brain would refuse: an unknown or inactive acting person
is `BrainForbidden`; raising a task needs a key, refuses a figure, replays the first task for a repeated key and is
`BrainConflict("idempotency_mismatch")` for the key with another body; a repeated fact or event id changes nothing.
Set `down = True` to make every call `BrainUnavailable`. The default people match devbrain's seed ids.
"""

from __future__ import annotations

import uuid
from dataclasses import replace
from datetime import UTC, datetime
from typing import Any

from .errors import BrainConflict, BrainForbidden, BrainInvalid, BrainNotFound, BrainUnavailable
from .schemas import (
    BrainPosition,
    Company,
    ContextItem,
    ContextQuery,
    ContextResult,
    DataState,
    Delivery,
    Department,
    Fact,
    FactResult,
    MeetingSeries,
    MeetingStatements,
    Member,
    Meta,
    Org,
    Person,
    Positions,
    Project,
    Task,
    TaskRequest,
    WorkArea,
    has_figure,
)


def _pos(role: str, at: str, ref: str | None = None) -> BrainPosition:
    return BrainPosition(role, at, ref)


DEFAULT_PEOPLE: dict[str, tuple[Person, Positions]] = {
    pid: (Person(pid, name, title, "".join(w[0] for w in name.split()[:2])),
          Positions(pid, True, positions, frozenset(perms)))
    for pid, name, title, positions, perms in [
        ("rania", "Rania Aziz", "CFO", (_pos("cfo", "group"),),
         ["data.finance:read", "databoards:publish", "datalens:manage", "datarooms:open", "evidence:playbooks",
          "data.access:manage", "data.kpis:certify"]),
        ("yusuf", "Yusuf Ali", "CEO", (_pos("ceo", "group"),), ["data.finance:read", "databoards:publish"]),
        ("hana", "Hana Qureshi", "Receivables", (_pos("recv", "company", "co-development"),),
         ["data.finance:read", "datalens:manage", "datarooms:open"]),
        ("karim", "Karim Haddad", "Head of Development & Delivery", (_pos("hod", "department", "dep-dev-delivery"),),
         ["data.finance:read", "databoards:publish", "datarooms:open", "evidence:playbooks"]),
        ("layla", "Layla Khoury", "Project lead, Tréppan Tower", (_pos("lead", "project", "prj-trt"),),
         ["data.finance:read", "datarooms:open"]),
        ("yousef", "Yousef Saleh", "Team member", (_pos("emp", "project", "prj-trt"),), []),
    ]
}

DEFAULT_ORG = Org(
    companies=(Company("co-development", "Fakhruddin Properties Development"),),
    departments=(Department("dep-dev-delivery", "Development & Delivery", "co-development"),),
    projects=(
        Project("prj-trt", "Tréppan Tower", "co-development", "dep-dev-delivery", "layla"),
        Project("prj-finops-development", "Finance operations", "co-development", None, "rania",
                work_areas=tuple(WorkArea(f"prj-finops-development-{a.lower()}", a)
                                 for a in ("Receivables", "Treasury", "Tax", "Payables", "Close"))),
    ),
)


def derive_state(status: str, kind: str, current: DataState | None) -> DataState | None:
    """Integration plan 9.3, as Brain derives it (the same table devbrain uses)."""
    if kind == "under_review":
        return "under_review"
    if kind == "target_met":
        return "verified" if status == "done" else "figure_moved"
    if kind == "not_met":
        return "awaiting_figure" if status == "done" else None
    return current


class StubBrain:
    def __init__(self, people: dict[str, tuple[Person, Positions]] | None = None, org: Org | None = None,
                 context: list[tuple[ContextItem, set[str] | None]] | None = None,
                 series: list[MeetingSeries] | None = None,
                 statements: dict[str, MeetingStatements] | None = None) -> None:
        self.people_by_id = dict(DEFAULT_PEOPLE if people is None else people)
        self.org_value = org or DEFAULT_ORG
        # Each context item with the people who may open it (None: everybody).
        self.context = list(context or [])
        self.series = list(series or [])
        self.statements = dict(statements or {})
        self.tasks_by_id: dict[str, Task] = {}
        self.keys: dict[str, tuple[str, dict, str]] = {}
        self.facts: dict[str, str] = {}
        self.notifications: dict[str, dict[str, Any]] = {}
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self.down = False

    # -- helpers for tests -----------------------------------------------------------------------------------
    def calls_to(self, name: str) -> list[dict[str, Any]]:
        return [args for called, args in self.calls if called == name]

    def mark(self, task_id: str, status: str) -> Task:
        """The owner moves the task on Brain's board."""
        task = replace(self.tasks_by_id[task_id], status=status, updated_at=datetime.now(UTC))
        self.tasks_by_id[task_id] = task
        return task

    def _call(self, name: str, **args: Any) -> None:
        self.calls.append((name, args))
        if self.down:
            raise BrainUnavailable("stub Brain is down")

    def _acting(self, acting: str) -> None:
        found = self.people_by_id.get(acting)
        if found is None or not found[1].active:
            raise BrainForbidden(403, "forbidden", "That person has no access to Brain.")

    def _project(self, project_id: str) -> Project:
        for p in self.org_value.projects:
            if p.id == project_id:
                return p
        raise BrainNotFound(404, "not_found", "No such project.")

    # -- BrainPort -------------------------------------------------------------------------------------------
    def meta(self) -> Meta:
        self._call("meta")
        return Meta("1", "stub")

    def people(self, ids) -> list[Person]:
        self._call("people", ids=list(ids))
        return [self.people_by_id[i][0] for i in dict.fromkeys(ids) if i in self.people_by_id]

    def search_people(self, query: str, limit: int = 20) -> list[Person]:
        self._call("search_people", query=query, limit=limit)
        q = query.casefold()
        return [p for p, _ in self.people_by_id.values() if q in p.name.casefold() or q in p.title.casefold()][:limit]

    def positions(self, person_id: str) -> Positions | None:
        self._call("positions", person_id=person_id)
        found = self.people_by_id.get(person_id)
        return found[1] if found else None

    def org(self) -> Org:
        self._call("org")
        return self.org_value

    def project_members(self, acting: str, project_id: str) -> list[Member]:
        self._call("project_members", acting=acting, project_id=project_id)
        self._acting(acting)
        project = self._project(project_id)
        open_tasks: dict[str, int] = {}
        for t in self.tasks_by_id.values():
            if t.project_id == project_id and t.status in ("open", "in_progress") and t.owner_id:
                open_tasks[t.owner_id] = open_tasks.get(t.owner_id, 0) + 1
        ids = {project.lead_id, *open_tasks} - {None}
        return [Member(i, self.people_by_id[i][0].name, project_role="lead" if i == project.lead_id else "member",
                       open_tasks=open_tasks.get(i, 0)) for i in sorted(ids) if i in self.people_by_id]  # type: ignore[arg-type]

    def create_task(self, acting: str, request: TaskRequest, idempotency_key: str) -> Task:
        self._call("create_task", acting=acting, request=request, idempotency_key=idempotency_key)
        if not idempotency_key:
            raise ValueError("raising a task needs an idempotency key")
        if has_figure(request.title) or has_figure(request.description):
            raise BrainInvalid(422, "figure_in_title", "No figure in a task.")
        self._acting(acting)
        body = request.to_json()
        if idempotency_key in self.keys:
            first_acting, first_body, task_id = self.keys[idempotency_key]
            if (first_acting, first_body) != (acting, body):
                raise BrainConflict(409, "idempotency_mismatch", "Key used for another task.")
            return self.tasks_by_id[task_id]
        self._project(request.project_id)
        if request.owner_id not in self.people_by_id:
            raise BrainInvalid(422, "invalid", "Unknown owner.")
        now = datetime.now(UTC)
        task_id = f"tsk-{uuid.uuid4().hex[:12]}"
        task = Task(id=task_id, project_id=request.project_id, title=request.title, status="open",
                    url=f"/projects/{request.project_id}/tasks/{task_id}", link_id=request.link_id,
                    work_area_id=request.work_area_id, parent_task_id=request.parent_task_id,
                    owner_id=request.owner_id, raiser_id=acting, watchers=tuple(sorted(set(request.watchers))),
                    due_date=request.due_date, created_at=now, updated_at=now)
        self.tasks_by_id[task_id] = task
        self.keys[idempotency_key] = (acting, body, task_id)
        return task

    def tasks(self, ids=(), link_ids=()) -> list[Task]:
        self._call("tasks", ids=list(ids), link_ids=list(link_ids))
        return [t for t in self.tasks_by_id.values() if t.id in ids or (t.link_id and t.link_id in link_ids)]

    def add_fact(self, task_id: str, fact: Fact) -> FactResult:
        self._call("add_fact", task_id=task_id, fact=fact)
        task = self.tasks_by_id.get(task_id)
        if task is None:
            raise BrainNotFound(404, "not_found", "No such task.")
        if fact.fact_id in self.facts:
            if self.facts[fact.fact_id] != task_id:
                raise BrainConflict(409, "idempotency_mismatch", "Fact id given for another task.")
            return FactResult(task_id, fact.fact_id, task.data_state, applied=False)
        self.facts[fact.fact_id] = task_id
        state = derive_state(task.status, fact.kind, task.data_state)
        self.tasks_by_id[task_id] = replace(task, data_state=state, updated_at=datetime.now(UTC))
        return FactResult(task_id, fact.fact_id, state, applied=True)

    def add_watcher(self, acting: str, task_id: str, person_id: str) -> Task:
        self._call("add_watcher", acting=acting, task_id=task_id, person_id=person_id)
        self._acting(acting)
        task = self.tasks_by_id.get(task_id)
        if task is None:
            raise BrainNotFound(404, "not_found", "No such task.")
        updated = replace(task, watchers=tuple(sorted({*task.watchers, person_id})))
        self.tasks_by_id[task_id] = updated
        return updated

    def notify(self, event: dict[str, Any]) -> Delivery:
        self._call("notify", event=event)
        if has_figure(event.get("text")):
            raise BrainInvalid(422, "figure_in_title", "No figure in a notification.")
        duplicate = event["id"] in self.notifications
        self.notifications.setdefault(event["id"], event)
        return Delivery(event["id"], accepted=True, duplicate=duplicate)

    def context_search(self, acting: str, query: ContextQuery) -> ContextResult:
        self._call("context_search", acting=acting, query=query)
        self._acting(acting)
        items, hidden = [], 0
        for item, readers in self.context:
            if item.kind not in query.kinds or (query.project_ids and item.project_id not in query.project_ids):
                continue
            if readers is not None and acting not in readers:
                hidden += 1
                continue
            items.append(item)
        return ContextResult(tuple(items[:query.limit]), hidden)

    def meeting_series(self, acting: str, project_id: str | None = None) -> list[MeetingSeries]:
        self._call("meeting_series", acting=acting, project_id=project_id)
        self._acting(acting)
        return [s for s in self.series if project_id is None or s.project_id == project_id]

    def meeting_statements(self, acting: str, meeting_id: str) -> MeetingStatements:
        self._call("meeting_statements", acting=acting, meeting_id=meeting_id)
        self._acting(acting)
        if meeting_id not in self.statements:
            raise BrainNotFound(404, "not_found", "No such meeting.")
        return self.statements[meeting_id]
