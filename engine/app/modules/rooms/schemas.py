"""Requests, in the app's shapes (RoomCreate, MessageCreate... in web/src/features/data/types.ts), with the additive
fields. An answer card is posted by its id only: a card sent by the browser could say anything."""

from __future__ import annotations

from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field


def _clean(words: str) -> str:
    return words.replace("\x00", "").strip()


Ref = Annotated[str, AfterValidator(_clean), Field(min_length=1, max_length=200)]
Title = Annotated[str, AfterValidator(_clean), Field(max_length=140)]
Words = Annotated[str, AfterValidator(_clean), Field(max_length=4000)]


class Body(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Subject(Body):
    kind: Literal["figure", "signal", "case", "blank"]
    ref: Annotated[str, AfterValidator(_clean), Field(max_length=200)] = ""


class RoomIn(Body):
    title: Title
    description: Words | None = None
    subject: Subject
    kpi: Ref
    slice: Ref = "Group"


class Filing(Body):
    kind: Literal["department", "project"]
    ref: Ref


class RoomPatch(Body):
    title: Title | None = None
    description: Words | None = None
    filedUnder: Filing | None = None


class MemberIn(Body):
    person: Ref


class Handover(Body):
    to: Ref


class EvidenceIn(Body):
    kind: Literal["figure", "answer", "transactions", "document", "case"]
    ref: Ref
    label: Annotated[str, AfterValidator(_clean), Field(max_length=300)] = ""
    # Additive: the place of a figure or its transactions; the room's own when not given.
    slice: Ref | None = None


class DataIn(Body):
    widget: Ref
    slice: Ref | None = None
    mode: Literal["snapshot", "live"]
    days: Literal[1, 7, 14, 30] | None = None


Evidence = Annotated[list[EvidenceIn], Field(max_length=20)]


class MessageIn(Body):
    text: Words | None = None
    evidence: Evidence = Field(default_factory=list)
    data: DataIn | None = None
    answer: Ref | None = None


class MessageEdit(Body):
    text: Words


class EvidenceList(Body):
    evidence: Evidence


class DecisionTask(Body):
    title: Title
    owner: Ref
    due: date
    target: float = Field(allow_inf_nan=False)
    direction: Literal["min", "max"] | None = None


class DecisionIn(Body):
    text: Words
    evidence: Evidence
    tasks: list[DecisionTask] = Field(default_factory=list, max_length=10)


class Reason(Body):
    reason: Annotated[str, AfterValidator(_clean), Field(max_length=1000)] = ""


class Close(Body):
    outcome: Literal["decision", "tasks", "none"]
    filedUnder: Filing | None = None


class Series(Body):
    series: Ref
    meetsAt: datetime
    everyDays: int | None = Field(None, ge=1, le=92)
