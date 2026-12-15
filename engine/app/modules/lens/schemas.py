"""Requests, in the app's shapes (web/src/features/data/types.ts). Answers are built by the services."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

Kind = Literal["plan", "threshold", "trend", "reconciliation", "restatement", "quality", "opportunity"]
Slice = Literal["project", "company", "counterparty", "account"]
Op = Literal["below", "above", "changes_by"]
Frequency = Literal["first_load", "every_load"]
Channel = Literal["app", "email", "whatsapp"]
Source = Literal["rooms", "meetings", "tasks", "mail", "whatsapp"]
Words = Field(min_length=1, max_length=400)


class Body(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Goal(Body):
    op: Literal["min", "max", "norise", "none"]
    value: float | None = Field(None, allow_inf_nan=False)


class Watches(Body):
    boards: list[str] = Field(default_factory=list, max_length=20)
    kpis: list[str] = Field(default_factory=list, max_length=20)
    tables: list[str] = Field(default_factory=list, max_length=20)


class Rule(Body):
    kind: Kind
    text: str = Field("", max_length=400)
    threshold: float | None = Field(None, allow_inf_nan=False)


class Audience(Body):
    groups: list[str] = Field(default_factory=list, max_length=10)
    people: list[str] = Field(default_factory=list, max_length=50)


class LensCreate(Body):
    name: str = Field(min_length=1, max_length=120)
    objective: str = Words
    kind: Kind
    watches: Watches = Field(default_factory=Watches)
    rule: Rule
    slice: Slice
    audience: Audience
    escalateAfterDays: int = Field(7, ge=0, le=90)
    owner: str = Field("", max_length=120)
    kpi: str | None = None
    goal: Goal | None = None


class LensPatch(Body):
    name: str | None = Field(None, min_length=1, max_length=120)
    objective: str | None = Field(None, min_length=1, max_length=400)
    kind: Kind | None = None
    watches: Watches | None = None
    rule: Rule | None = None
    slice: Slice | None = None
    audience: Audience | None = None
    escalateAfterDays: int | None = Field(None, ge=0, le=90)
    owner: str | None = Field(None, max_length=120)
    kpi: str | None = None
    goal: Goal | None = None


class Dismiss(Body):
    reason: str = Field("", max_length=500)


class Snooze(Body):
    until: datetime


class Subscription(Body):
    lens: str
    widget: str


class Statement(Body):
    """The meeting line a "tell me when" came from (ids only)."""
    meeting: str = Field(min_length=1, max_length=200)
    statement: str = Field(min_length=1, max_length=200)


class AlertCreate(Body):
    widget: str
    slice: str = "Group"
    op: Op
    value: float = Field(allow_inf_nan=False)
    frequency: Frequency = "first_load"
    alsoTell: list[str] = Field(default_factory=list, max_length=20)
    channels: list[Channel] = Field(default_factory=lambda: ["app"])
    source: Statement | None = None


class AlertPatch(Body):
    widget: str | None = None
    slice: str | None = None
    op: Op | None = None
    value: float | None = Field(None, allow_inf_nan=False)
    frequency: Frequency | None = None
    alsoTell: list[str] | None = Field(None, max_length=20)
    channels: list[Channel] | None = None
    status: Literal["on", "paused"] | None = None


class WatchCreate(Body):
    widget: str
    sources: list[Source]
    about: str = Field("Any project", max_length=200)
    frequency: Literal["digest", "live"] = "digest"


class WatchPatch(Body):
    sources: list[Source] | None = None
    about: str | None = Field(None, max_length=200)
    frequency: Literal["digest", "live"] | None = None
