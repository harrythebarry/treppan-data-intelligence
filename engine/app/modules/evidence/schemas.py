"""Request bodies, in the app's shapes (web/src/features/data/types.ts)."""

from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

SourceKind = Literal["figure", "bank", "ledger", "mail", "documents", "meeting", "whatsapp", "portal", "approvals", "other"]
DraftedFrom = Literal["meeting", "figure", "room", "checklist", "playbook", "manual"]


class Body(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Source(Body):
    kind: SourceKind
    label: str = Field(min_length=1, max_length=120)


class DescriptionIn(Body):
    what: str = Field(max_length=1000)
    where: list[Source] = Field(max_length=10)
    by: date | None = None
    confirm: str | None = Field(None, max_length=120)
    draftedFrom: DraftedFrom = "manual"
    playbook: str | None = Field(None, max_length=120)


class PlaybookIn(Body):
    name: str = Field(max_length=80)
    what: str = Field(max_length=1000)
    where: list[Source] = Field(max_length=10)


class PlaybookPatch(Body):
    name: str | None = Field(None, max_length=80)
    what: str | None = Field(None, max_length=1000)
    where: list[Source] | None = Field(None, max_length=10)


class ClaimSource(Body):
    """Where a statement is held: it is read there as whoever is looking, and never copied."""
    meeting: str | None = Field(None, max_length=120)
    statement: str | None = Field(None, max_length=120)
    room: str | None = Field(None, max_length=120)
    message: str | None = Field(None, max_length=120)


class ClaimIn(Body):
    text: str = Field("", max_length=600)
    where: str = Field("", max_length=120)
    kpi: str = Field(max_length=80)
    source: ClaimSource | None = None


class DecisionIn(Body):
    what: Literal["accept", "wait", "more", "correct", "confirm", "reopen", "override"]
    reason: str | None = Field(None, max_length=1000)


class ReasonIn(Body):
    reason: str = Field("", max_length=1000)


class PackIn(Body):
    type: Literal["case", "figure", "decision", "task"]
    id: str | None = Field(None, max_length=120)
    kpi: str | None = Field(None, max_length=80)
    slice: str | None = Field(None, max_length=200)
