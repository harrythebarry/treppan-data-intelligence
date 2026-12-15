"""Contracts of Brain's integration API (`/internal/data/v1`). The prose is `docs/contracts/brain-integration.md`.

JSON is snake_case, as in the rest of Brain. Ids are Brain's: a person is their task-engine account id (the id
tasks use); companies, departments and projects are Brain's ids. No contact detail (email, phone) is ever sent.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

CONTRACT_VERSION = "1"

TaskStatus = Literal["open", "in_progress", "done", "cancelled"]
DataState = Literal["awaiting_figure", "verified", "figure_moved", "under_review"]
FactKind = Literal["target_met", "not_met", "under_review"]
Channel = Literal["app", "email", "whatsapp"]
ContextKind = Literal["meeting", "mail", "whatsapp", "task", "document"]
CONTEXT_KINDS: tuple[ContextKind, ...] = ("meeting", "mail", "whatsapp", "task", "document")


class _Out(BaseModel):
    model_config = ConfigDict(extra="forbid")


class _In(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


# ---------------------------------------------------------------- people and the organisation

class PersonOut(_Out):
    id: str = Field(description="Task-engine account id")
    name: str
    title: str = ""
    initials: str = ""
    active: bool = Field(True, description="False when the person may no longer sign in to Brain")


class PeopleOut(_Out):
    items: list[PersonOut]


class CompanyOut(_Out):
    id: str
    name: str


class DepartmentOut(_Out):
    id: str
    name: str
    company_id: str


class WorkAreaOut(_Out):
    id: str = Field(description="The area's parent task id in the task engine")
    name: str


class ProjectOut(_Out):
    id: str
    name: str
    company_id: str | None = None
    department_id: str | None = None
    lead_id: str | None = None
    archived: bool = False
    work_areas: list[WorkAreaOut] = []


class OrgOut(_Out):
    companies: list[CompanyOut]
    departments: list[DepartmentOut]
    projects: list[ProjectOut]


class PositionOut(_Out):
    role: str
    at: Literal["group", "company", "department", "project"]
    ref: str | None = None


class PositionsOut(_Out):
    person_id: str
    active: bool
    positions: list[PositionOut]
    perms: list[str]


class MemberOut(_Out):
    person_id: str
    name: str
    title: str = ""
    project_role: str = Field("member", description="lead, member or viewer, as the project's Team tab says")
    open_tasks: int = Field(0, ge=0, description="Open tasks they own on this project, for Brain's workload ranking")


class MembersOut(_Out):
    items: list[MemberOut]


# ---------------------------------------------------------------- tasks

class TaskCreateRequest(_In):
    link_id: str = Field(min_length=1, max_length=100, description="The engine's link id; stored on the task")
    project_id: str = Field(min_length=1)
    work_area_id: str | None = Field(None, description="Parent task of the work area; none files it at the top level")
    parent_task_id: str | None = Field(None, description="Add as a subtask of an open task (Raise task, step 1)")
    owner_id: str = Field(min_length=1)
    due_date: date
    title: str = Field(min_length=1, max_length=200, description="Names and directions only: no figure")
    description: str | None = Field(None, max_length=4000, description="Plain text, no figure")
    watchers: list[str] = Field(default_factory=list, max_length=20)
    add_owner_to_project: bool = Field(True, description="Confirming an owner who is not on the project adds them")


class TaskOut(_Out):
    id: str
    link_id: str | None = None
    project_id: str
    work_area_id: str | None = None
    parent_task_id: str | None = None
    title: str
    owner_id: str | None = None
    raiser_id: str | None = None
    watchers: list[str] = []
    due_date: date | None = None
    status: TaskStatus
    data_state: DataState | None = Field(None, description="Brain's state from the engine's facts")
    deleted: bool = False
    url: str = Field(description="Brain's path to the task, for a link")
    created_at: datetime
    updated_at: datetime


class TaskPageOut(_Out):
    items: list[TaskOut]
    next: str | None = None


class FactRequest(_In):
    fact_id: str = Field(min_length=1, max_length=100, description="Stable id; a repeat is ignored")
    kind: FactKind
    load_id: str = Field(min_length=1)
    at: datetime


class FactOut(_Out):
    task_id: str
    fact_id: str
    data_state: DataState | None
    applied: bool = Field(description="False when this fact id was seen before")


class WatcherRequest(_In):
    person_id: str = Field(min_length=1)


# ---------------------------------------------------------------- notifications (the outbox event)

class EventObject(_In):
    type: str = Field(min_length=1)
    id: str = Field(min_length=1)


class NotificationRequest(_In):
    """An outbox event (ARCHITECTURE section 8), delivered by Brain."""

    id: str = Field(min_length=1, max_length=100)
    type: str = Field(min_length=1, max_length=100)
    at: datetime
    to: list[str] = Field(min_length=1, max_length=500)
    object: EventObject
    text: str = Field(min_length=1, max_length=300, description="Names and directions only: no figure")
    link: str = Field(pattern=r"^/data(/[^\s]*)?$", max_length=500)
    channels: list[Channel] = Field(default_factory=lambda: ["app"], min_length=1)
    bundle: bool = True


class NotificationOut(_Out):
    id: str
    accepted: bool
    duplicate: bool


# ---------------------------------------------------------------- context and meetings

class Period(_In):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    from_: date = Field(alias="from")
    to: date


class ContextSearchRequest(_In):
    project_ids: list[str] = Field(default_factory=list, max_length=20)
    counterparty: str | None = Field(None, max_length=200)
    period: Period | None = None
    terms: list[str] = Field(default_factory=list, max_length=10)
    kinds: list[ContextKind] = Field(default_factory=lambda: list(CONTEXT_KINDS))
    limit: int = Field(20, ge=1, le=50)


class ContextItemOut(_Out):
    kind: ContextKind
    id: str
    title: str
    at: datetime | None = None
    link: str = Field(description="Brain's path to open it")
    project_id: str | None = None


class ContextSearchOut(_Out):
    items: list[ContextItemOut]
    hidden_count: int = Field(0, ge=0, description="Matches the person may not open: counted, never described")


class MeetingSeriesOut(_Out):
    id: str
    name: str
    project_id: str | None = None


class SeriesListOut(_Out):
    items: list[MeetingSeriesOut]


class MeetingOut(_Out):
    id: str
    title: str
    at: datetime | None = None
    series_id: str | None = None


class StatementOut(_Out):
    id: str
    speaker_id: str | None = None
    speaker_name: str
    text: str
    at_seconds: float | None = None


class MeetingStatementsOut(_Out):
    meeting: MeetingOut
    items: list[StatementOut]


class MetaOut(_Out):
    contract: str = CONTRACT_VERSION
    service: str
