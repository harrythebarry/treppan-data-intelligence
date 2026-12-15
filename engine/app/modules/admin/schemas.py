"""Request bodies of the admin routes."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class ReasonIn(BaseModel):
    """Every admin change says why."""

    model_config = ConfigDict(extra="forbid")
    reason: str | None = Field(None, max_length=500)


class ScheduleIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    schedule: str = Field(pattern="^(manual|hourly|daily|weekly)$")
    scheduleTime: str = Field("06:00", pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    enabled: bool = True
    reason: str | None = Field(None, max_length=500)
