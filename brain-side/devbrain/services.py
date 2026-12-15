"""devbrain's implementation of `BrainServices`: the seed for people and the organisation, SQLite for the rest.

Where Brain would apply its own rules (who may open a project, what a task's state is), devbrain applies the
simple rule in `Seed.can_open` and the state table of the integration plan, section 9.3.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from datetime import UTC, datetime

from integration_api.errors import Conflict, Forbidden, Invalid, NotFound
from integration_api.schemas import (
    CompanyOut,
    ContextItemOut,
    ContextSearchOut,
    ContextSearchRequest,
    DataState,
    DepartmentOut,
    FactOut,
    FactRequest,
    MeetingOut,
    MeetingSeriesOut,
    MeetingStatementsOut,
    MemberOut,
    NotificationOut,
    NotificationRequest,
    OrgOut,
    PersonOut,
    PositionOut,
    PositionsOut,
    ProjectOut,
    StatementOut,
    TaskCreateRequest,
    TaskOut,
    TaskPageOut,
    WorkAreaOut,
)

from .seed import Seed
from .store import Store


def _now() -> datetime:
    return datetime.now(UTC)


def derive_state(status: str, kind: str, current: DataState | None) -> DataState | None:
    """Integration plan 9.3: what Brain shows once the engine reports a fact."""
    if kind == "under_review":
        return "under_review"
    if kind == "target_met":
        return "verified" if status == "done" else "figure_moved"
    if kind == "not_met":
        return "awaiting_figure" if status == "done" else None
    return current


class DevBrainServices:
    name = "devbrain"

    def __init__(self, seed: Seed, store: Store) -> None:
        self.seed = seed
        self.store = store
        for r in store.rows("SELECT project_id, person_id FROM members_added"):
            seed.extra_members.setdefault(r["project_id"], set()).add(r["person_id"])

    # ------------------------------------------------------------------ people and organisation
    def _person(self, person_id: str) -> PersonOut | None:
        p = self.seed.people.get(person_id)
        if p is None:
            return None
        return PersonOut(id=p.id, name=p.name, title=p.title, initials=p.initials, active=p.active)

    async def people(self, ids: list[str]) -> list[PersonOut]:
        return [p for p in (self._person(i) for i in ids) if p is not None]

    async def search_people(self, query: str, limit: int) -> list[PersonOut]:
        q = query.casefold()
        found = [p for p in self.seed.people.values() if q in p.name.casefold() or q in p.title.casefold()]
        found.sort(key=lambda p: (not p.name.casefold().startswith(q), p.name))
        return [self._person(p.id) for p in found[:limit]]  # type: ignore[misc]

    async def org(self) -> OrgOut:
        return OrgOut(
            companies=[CompanyOut(id=c["id"], name=c["name"]) for c in self.seed.companies],
            departments=[DepartmentOut(id=d["id"], name=d["name"], company_id=d["company_id"])
                         for d in self.seed.departments],
            projects=[ProjectOut(id=p.id, name=p.name, company_id=p.company_id, department_id=p.department_id,
                                 lead_id=p.lead_id, work_areas=[WorkAreaOut(id=i, name=n) for i, n in p.work_areas])
                      for p in self.seed.projects.values()],
        )

    async def positions(self, person_id: str) -> PositionsOut | None:
        p = self.seed.people.get(person_id)
        if p is None:
            return None
        return PositionsOut(person_id=p.id, active=p.active,
                            positions=[PositionOut(role=x.role, at=x.at, ref=x.ref) for x in p.positions],
                            perms=sorted(p.perms))

    def _project_for(self, acting: str, project_id: str):
        project = self.seed.projects.get(project_id)
        if project is None:
            raise NotFound("No such project.")
        if not self.seed.can_open(acting, project_id):
            raise Forbidden("You cannot see this project.")
        return project

    async def project_members(self, acting: str, project_id: str) -> list[MemberOut]:
        project = self._project_for(acting, project_id)
        open_by_owner: dict[str, int] = {}
        for r in self.store.rows("SELECT body FROM tasks"):
            t = json.loads(r["body"])
            if t["project_id"] == project_id and t["status"] in ("open", "in_progress") and not t["deleted"]:
                open_by_owner[t["owner_id"]] = open_by_owner.get(t["owner_id"], 0) + 1
        out = []
        for pid in sorted(self.seed.members_of(project_id)):
            p = self.seed.people[pid]
            out.append(MemberOut(person_id=pid, name=p.name, title=p.title,
                                 project_role="lead" if pid == project.lead_id else "member",
                                 open_tasks=open_by_owner.get(pid, 0)))
        return out

    # ------------------------------------------------------------------ tasks
    async def create_task(self, acting: str, body: TaskCreateRequest, idempotency_key: str) -> tuple[TaskOut, bool]:
        fingerprint = hashlib.sha256(
            json.dumps([acting, body.model_dump(mode="json")], sort_keys=True).encode()).hexdigest()
        earlier = self.store.row("SELECT request, body FROM tasks WHERE idempotency_key = ?", (idempotency_key,))
        if earlier is not None:
            if earlier["request"] != fingerprint:
                raise Conflict("This idempotency key was used for another task.", code="idempotency_mismatch")
            return TaskOut.model_validate_json(earlier["body"]), False

        project = self._project_for(acting, body.project_id)
        owner = self.seed.people.get(body.owner_id)
        if owner is None or not owner.active:
            raise Invalid("The owner is not somebody who can hold a task.")
        if body.work_area_id and body.work_area_id not in {i for i, _ in project.work_areas}:
            raise Invalid("That work area is not on this project.")
        if body.parent_task_id and self._task(body.parent_task_id) is None:
            raise Invalid("No such parent task.")
        for watcher in body.watchers:
            if watcher not in self.seed.people:
                raise Invalid("A watcher is not somebody Brain knows.")
        if body.owner_id not in self.seed.members_of(project.id):
            if not body.add_owner_to_project:
                raise Invalid("The owner is not on the project.")
            with self.store.tx() as db:
                db.execute("INSERT OR IGNORE INTO members_added VALUES (?, ?)", (project.id, body.owner_id))
            self.seed.extra_members.setdefault(project.id, set()).add(body.owner_id)

        now = _now()
        task_id = f"tsk-{uuid.uuid4().hex[:12]}"
        task = TaskOut(
            id=task_id, link_id=body.link_id, project_id=project.id, work_area_id=body.work_area_id,
            parent_task_id=body.parent_task_id, title=body.title, owner_id=body.owner_id, raiser_id=acting,
            watchers=sorted(set(body.watchers)), due_date=body.due_date, status="open", data_state=None,
            url=f"/projects/{project.id}/tasks/{task_id}", created_at=now, updated_at=now,
        )
        with self.store.tx() as db:
            seq = db.execute("SELECT COALESCE(MAX(seq), 0) + 1 FROM tasks").fetchone()[0]
            db.execute("INSERT INTO tasks (id, idempotency_key, request, body, link_id, seq) VALUES (?,?,?,?,?,?)",
                       (task_id, idempotency_key, fingerprint, task.model_dump_json(), body.link_id, seq))
        return task, True

    def _task(self, task_id: str) -> TaskOut | None:
        r = self.store.row("SELECT body FROM tasks WHERE id = ?", (task_id,))
        return TaskOut.model_validate_json(r["body"]) if r else None

    def _save(self, task: TaskOut) -> None:
        with self.store.tx() as db:
            db.execute("UPDATE tasks SET body = ? WHERE id = ?", (task.model_dump_json(), task.id))

    async def tasks(self, ids: list[str], link_ids: list[str], cursor: str | None, limit: int) -> TaskPageOut:
        after = int(cursor) if cursor and cursor.isdigit() else 0
        clauses, params = [], []
        if ids:
            clauses.append(f"id IN ({','.join('?' * len(ids))})")
            params += ids
        if link_ids:
            clauses.append(f"link_id IN ({','.join('?' * len(link_ids))})")
            params += link_ids
        rows = self.store.rows(
            f"SELECT seq, body FROM tasks WHERE ({' OR '.join(clauses)}) AND seq > ? ORDER BY seq LIMIT ?",
            [*params, after, limit + 1])
        page = rows[:limit]
        return TaskPageOut(items=[TaskOut.model_validate_json(r["body"]) for r in page],
                           next=str(page[-1]["seq"]) if len(rows) > limit else None)

    async def add_fact(self, task_id: str, fact: FactRequest) -> FactOut:
        task = self._task(task_id)
        if task is None:
            raise NotFound("No such task.")
        seen = self.store.row("SELECT task_id FROM facts WHERE fact_id = ?", (fact.fact_id,))
        if seen is not None:
            if seen["task_id"] != task_id:
                raise Conflict("This fact id was given for another task.", code="idempotency_mismatch")
            return FactOut(task_id=task_id, fact_id=fact.fact_id, data_state=task.data_state, applied=False)
        state = derive_state(task.status, fact.kind, task.data_state)
        updated = task.model_copy(update={"data_state": state, "updated_at": _now()})
        with self.store.tx() as db:
            db.execute("INSERT INTO facts VALUES (?,?,?,?,?)",
                       (fact.fact_id, task_id, fact.kind, fact.load_id, fact.at.isoformat()))
            db.execute("UPDATE tasks SET body = ? WHERE id = ?", (updated.model_dump_json(), task_id))
        return FactOut(task_id=task_id, fact_id=fact.fact_id, data_state=state, applied=True)

    async def add_watcher(self, acting: str, task_id: str, person_id: str) -> TaskOut:
        task = self._task(task_id)
        if task is None:
            raise NotFound("No such task.")
        self._project_for(acting, task.project_id)
        if person_id not in self.seed.people:
            raise Invalid("A watcher is not somebody Brain knows.")
        if person_id in task.watchers:
            return task
        updated = task.model_copy(update={"watchers": sorted({*task.watchers, person_id}), "updated_at": _now()})
        self._save(updated)
        return updated

    def set_status(self, acting: str, task_id: str, status: str) -> TaskOut:
        """devbrain's stand-in for the task board: the owner marks a task done (or reopens it)."""
        task = self._task(task_id)
        if task is None:
            raise NotFound("No such task.")
        if acting != task.owner_id:
            raise Forbidden("Only the task's owner changes its status here.")
        state = task.data_state
        if status == "done" and state == "figure_moved":
            state = "verified"
        updated = task.model_copy(update={"status": status, "data_state": state, "updated_at": _now()})
        self._save(updated)
        return updated

    def tasks_for(self, person_id: str) -> list[TaskOut]:
        out = [TaskOut.model_validate_json(r["body"]) for r in self.store.rows("SELECT body FROM tasks ORDER BY seq")]
        return [t for t in out if person_id in (t.owner_id, t.raiser_id, *t.watchers)]

    # ------------------------------------------------------------------ notifications
    async def deliver(self, event: NotificationRequest) -> NotificationOut:
        with self.store.tx() as db:
            inserted = db.execute(
                "INSERT OR IGNORE INTO notifications (id, type, at, recipients, object, text, link, channels, bundle)"
                " VALUES (?,?,?,?,?,?,?,?,?)",
                (event.id, event.type, event.at.isoformat(), json.dumps(event.to),
                 json.dumps(event.object.model_dump()), event.text, event.link, json.dumps(event.channels),
                 int(event.bundle)),
            ).rowcount
        return NotificationOut(id=event.id, accepted=True, duplicate=inserted == 0)

    # ------------------------------------------------------------------ context and meetings
    async def context_search(self, acting: str, query: ContextSearchRequest) -> ContextSearchOut:
        terms = [t.casefold() for t in query.terms]
        items, hidden = [], 0
        for r in self.seed.records:
            if r["kind"] not in query.kinds:
                continue
            if query.project_ids and r.get("project_id") not in query.project_ids:
                continue
            if query.counterparty and (r.get("counterparty") or "").casefold() != query.counterparty.casefold():
                continue
            at = datetime.fromisoformat(r["at"].replace("Z", "+00:00")) if r.get("at") else None
            if query.period and at and not (query.period.from_ <= at.date() <= query.period.to):
                continue
            if terms and not any(t in [x.casefold() for x in r.get("terms") or []] or t in r["title"].casefold()
                                 for t in terms):
                continue
            if not self.seed.can_open(acting, r.get("project_id")):
                hidden += 1
                continue
            items.append(ContextItemOut(kind=r["kind"], id=r["id"], title=r["title"], at=at,
                                        link=f"/{r['kind']}s/{r['id']}", project_id=r.get("project_id")))
        items.sort(key=lambda i: i.at or datetime.min.replace(tzinfo=UTC), reverse=True)
        return ContextSearchOut(items=items[:query.limit], hidden_count=hidden)

    async def meeting_series(self, acting: str, project_id: str | None) -> list[MeetingSeriesOut]:
        return [MeetingSeriesOut(id=s["id"], name=s["name"], project_id=s.get("project_id"))
                for s in self.seed.series
                if (project_id is None or s.get("project_id") == project_id)
                and self.seed.can_open(acting, s.get("project_id"))]

    async def meeting_statements(self, acting: str, meeting_id: str) -> MeetingStatementsOut:
        m = self.seed.meetings.get(meeting_id)
        if m is None:
            raise NotFound("No such meeting.")
        if not self.seed.can_open(acting, m.get("project_id")):
            raise Forbidden("You cannot open this meeting.")
        return MeetingStatementsOut(
            meeting=MeetingOut(id=m["id"], title=m["title"], at=m.get("at"), series_id=m.get("series_id")),
            items=[StatementOut(**s) for s in m.get("statements") or []],
        )
