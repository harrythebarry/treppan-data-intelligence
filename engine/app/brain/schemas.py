"""Typed results of Brain's integration API. Contract: docs/contracts/brain-integration.md.

Frozen dataclasses, read from Brain's snake_case JSON with `from_json`. Unknown fields are ignored, so Brain may add
fields (an additive change) without breaking the engine.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from datetime import date, datetime
from typing import Any, Literal

TaskStatus = Literal["open", "in_progress", "done", "cancelled"]
DataState = Literal["awaiting_figure", "verified", "figure_moved", "under_review"]
FactKind = Literal["target_met", "not_met", "under_review"]
ContextKind = Literal["meeting", "mail", "whatsapp", "task", "document"]
CONTEXT_KINDS: tuple[str, ...] = ("meeting", "mail", "whatsapp", "task", "document")
_DIGIT = re.compile(r"\d")


def has_figure(text: str | None) -> bool:
    """The app's rule (`hasFigure`): any digit is a figure. Brain refuses such text too."""
    return bool(text) and bool(_DIGIT.search(text or ""))


def _dt(value: Any) -> datetime | None:
    return datetime.fromisoformat(value.replace("Z", "+00:00")) if isinstance(value, str) and value else None


def _d(value: Any) -> date | None:
    return date.fromisoformat(value) if isinstance(value, str) and value else None


@dataclass(frozen=True)
class Meta:
    contract: str
    service: str

    @classmethod
    def from_json(cls, d: dict) -> Meta:
        return cls(contract=str(d["contract"]), service=str(d.get("service", "")))


@dataclass(frozen=True)
class Person:
    id: str
    name: str
    title: str = ""
    initials: str = ""
    active: bool = True

    @classmethod
    def from_json(cls, d: dict) -> Person:
        return cls(id=d["id"], name=d["name"], title=d.get("title") or "", initials=d.get("initials") or "",
                   active=bool(d.get("active", True)))


@dataclass(frozen=True)
class BrainPosition:
    role: str
    at: str
    ref: str | None = None

    def as_claim(self) -> dict:
        return {"role": self.role, "at": self.at, "ref": self.ref}


@dataclass(frozen=True)
class Positions:
    """What a person token would carry for this person now (for jobs that run later as them)."""

    person_id: str
    active: bool
    positions: tuple[BrainPosition, ...]
    perms: frozenset[str]

    @classmethod
    def from_json(cls, d: dict) -> Positions:
        return cls(person_id=d["person_id"], active=bool(d["active"]),
                   positions=tuple(BrainPosition(p["role"], p["at"], p.get("ref")) for p in d.get("positions") or []),
                   perms=frozenset(d.get("perms") or []))


@dataclass(frozen=True)
class Company:
    id: str
    name: str


@dataclass(frozen=True)
class Department:
    id: str
    name: str
    company_id: str


@dataclass(frozen=True)
class WorkArea:
    id: str
    name: str


@dataclass(frozen=True)
class Project:
    id: str
    name: str
    company_id: str | None = None
    department_id: str | None = None
    lead_id: str | None = None
    archived: bool = False
    work_areas: tuple[WorkArea, ...] = ()


@dataclass(frozen=True)
class Org:
    companies: tuple[Company, ...]
    departments: tuple[Department, ...]
    projects: tuple[Project, ...]

    @classmethod
    def from_json(cls, d: dict) -> Org:
        return cls(
            companies=tuple(Company(c["id"], c["name"]) for c in d.get("companies") or []),
            departments=tuple(Department(x["id"], x["name"], x["company_id"]) for x in d.get("departments") or []),
            projects=tuple(Project(
                id=p["id"], name=p["name"], company_id=p.get("company_id"), department_id=p.get("department_id"),
                lead_id=p.get("lead_id"), archived=bool(p.get("archived", False)),
                work_areas=tuple(WorkArea(a["id"], a["name"]) for a in p.get("work_areas") or []),
            ) for p in d.get("projects") or []),
        )


@dataclass(frozen=True)
class Member:
    person_id: str
    name: str
    title: str = ""
    project_role: str = "member"
    open_tasks: int = 0

    @classmethod
    def from_json(cls, d: dict) -> Member:
        return cls(person_id=d["person_id"], name=d["name"], title=d.get("title") or "",
                   project_role=d.get("project_role") or "member", open_tasks=int(d.get("open_tasks") or 0))


@dataclass(frozen=True)
class TaskRequest:
    """Raise a task in Brain. The title and description carry names and directions only."""

    link_id: str
    project_id: str
    owner_id: str
    due_date: date
    title: str
    work_area_id: str | None = None
    parent_task_id: str | None = None
    description: str | None = None
    watchers: tuple[str, ...] = ()
    add_owner_to_project: bool = True

    def to_json(self) -> dict:
        body = asdict(self)
        body["due_date"] = self.due_date.isoformat()
        body["watchers"] = list(self.watchers)
        return body


@dataclass(frozen=True)
class Task:
    id: str
    project_id: str
    title: str
    status: TaskStatus
    url: str
    link_id: str | None = None
    work_area_id: str | None = None
    parent_task_id: str | None = None
    owner_id: str | None = None
    raiser_id: str | None = None
    watchers: tuple[str, ...] = ()
    due_date: date | None = None
    data_state: DataState | None = None
    deleted: bool = False
    created_at: datetime | None = None
    updated_at: datetime | None = None

    @property
    def done(self) -> bool:
        return self.status == "done"

    @classmethod
    def from_json(cls, d: dict) -> Task:
        return cls(id=d["id"], project_id=d["project_id"], title=d["title"], status=d["status"], url=d["url"],
                   link_id=d.get("link_id"), work_area_id=d.get("work_area_id"),
                   parent_task_id=d.get("parent_task_id"), owner_id=d.get("owner_id"), raiser_id=d.get("raiser_id"),
                   watchers=tuple(d.get("watchers") or []), due_date=_d(d.get("due_date")),
                   data_state=d.get("data_state"), deleted=bool(d.get("deleted", False)),
                   created_at=_dt(d.get("created_at")), updated_at=_dt(d.get("updated_at")))


@dataclass(frozen=True)
class Fact:
    """A fact the engine found on a load. `fact_id` is stable: a repeat is ignored by Brain."""

    fact_id: str
    kind: FactKind
    load_id: str
    at: datetime

    def to_json(self) -> dict:
        return {"fact_id": self.fact_id, "kind": self.kind, "load_id": self.load_id, "at": self.at.isoformat()}


@dataclass(frozen=True)
class FactResult:
    task_id: str
    fact_id: str
    data_state: DataState | None
    applied: bool

    @classmethod
    def from_json(cls, d: dict) -> FactResult:
        return cls(task_id=d["task_id"], fact_id=d["fact_id"], data_state=d.get("data_state"),
                   applied=bool(d["applied"]))


@dataclass(frozen=True)
class Delivery:
    id: str
    accepted: bool
    duplicate: bool

    @classmethod
    def from_json(cls, d: dict) -> Delivery:
        return cls(id=d["id"], accepted=bool(d["accepted"]), duplicate=bool(d["duplicate"]))


@dataclass(frozen=True)
class ContextQuery:
    project_ids: tuple[str, ...] = ()
    counterparty: str | None = None
    period: tuple[date, date] | None = None
    terms: tuple[str, ...] = ()
    kinds: tuple[str, ...] = CONTEXT_KINDS
    limit: int = 20

    def to_json(self) -> dict:
        body: dict[str, Any] = {"project_ids": list(self.project_ids), "terms": list(self.terms),
                                "kinds": list(self.kinds), "limit": self.limit}
        if self.counterparty:
            body["counterparty"] = self.counterparty
        if self.period:
            body["period"] = {"from": self.period[0].isoformat(), "to": self.period[1].isoformat()}
        return body


@dataclass(frozen=True)
class ContextItem:
    kind: ContextKind
    id: str
    title: str
    link: str
    at: datetime | None = None
    project_id: str | None = None


@dataclass(frozen=True)
class ContextResult:
    items: tuple[ContextItem, ...]
    hidden_count: int = 0

    @classmethod
    def from_json(cls, d: dict) -> ContextResult:
        return cls(items=tuple(ContextItem(kind=i["kind"], id=i["id"], title=i["title"], link=i["link"],
                                           at=_dt(i.get("at")), project_id=i.get("project_id"))
                               for i in d.get("items") or []),
                   hidden_count=int(d.get("hidden_count") or 0))


@dataclass(frozen=True)
class MeetingSeries:
    id: str
    name: str
    project_id: str | None = None


@dataclass(frozen=True)
class Statement:
    id: str
    speaker_name: str
    text: str
    speaker_id: str | None = None
    at_seconds: float | None = None


@dataclass(frozen=True)
class MeetingStatements:
    meeting_id: str
    title: str
    at: datetime | None
    series_id: str | None
    statements: tuple[Statement, ...] = field(default_factory=tuple)

    @classmethod
    def from_json(cls, d: dict) -> MeetingStatements:
        m = d["meeting"]
        return cls(meeting_id=m["id"], title=m["title"], at=_dt(m.get("at")), series_id=m.get("series_id"),
                   statements=tuple(Statement(id=s["id"], speaker_name=s["speaker_name"], text=s["text"],
                                              speaker_id=s.get("speaker_id"), at_seconds=s.get("at_seconds"))
                                    for s in d.get("items") or []))
