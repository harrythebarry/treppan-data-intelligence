"""Requests, in the app's shapes (RaiseTaskInput in web/src/features/data/types.ts), with the additive fields."""

from __future__ import annotations

from datetime import date
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class Evidence(BaseModel):
    """How we will know it is done. Kept whole for the Evidence module."""
    model_config = ConfigDict(extra="allow", str_strip_whitespace=True)
    what: str = Field("", max_length=2000)
    where: list[Any] = Field(default_factory=list, max_length=30)
    draftedFrom: str = "figure"


class RaiseTask(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    title: str = Field(max_length=200)
    kpi: str
    slice: str = "Group"
    where: str = Field("", max_length=300)
    owner: str
    target: float | None = Field(None, allow_inf_nan=False)
    due: date
    evidence: Evidence
    playbook: str | None = None
    room: str | None = None
    # Additive: the place by id (else it is read from `where`), and which way the target is met.
    project: str | None = None
    workArea: str | None = None
    parent: str | None = None
    direction: Literal["min", "max"] | None = None
    signal: str | None = None
    watchers: list[str] = Field(default_factory=list, max_length=20)
