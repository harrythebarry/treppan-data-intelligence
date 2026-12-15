"""Request bodies of the access routes (camelCase as the app sends them)."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class GrantChangeIn(BaseModel):
    """The app's GrantChange plus the reason every change needs."""

    model_config = ConfigDict(extra="forbid")
    levels: dict[str, str] | None = None
    parts: dict[str, bool] | None = None
    controls: dict[str, bool] | None = None
    reason: str | None = Field(None, max_length=500)


class RoleCreateIn(BaseModel):
    """Add a role from a preset: its Brain role id, a name, an optional reach, and a reason."""

    model_config = ConfigDict(extra="forbid")
    id: str = Field(max_length=40)
    name: str = Field(max_length=80)
    preset: str = Field(max_length=40)
    scope: str | None = Field(None, max_length=20)
    reason: str | None = Field(None, max_length=500)


class MappingItem(BaseModel):
    model_config = ConfigDict(extra="forbid")
    business: str = Field(max_length=120)
    projects: list[str] | None = Field(None, max_length=200)


class MappingIn(BaseModel):
    """What one Brain company, department or project maps to; an empty list unmaps it."""

    model_config = ConfigDict(extra="forbid")
    items: list[MappingItem] = Field(max_length=20)
    reason: str | None = Field(None, max_length=500)
