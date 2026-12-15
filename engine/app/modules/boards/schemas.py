"""Request bodies of the Databoards routes (camelCase, as the app sends them)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.modules.figures.schemas import FiltersIn

Id = Field(min_length=1, max_length=120)
Size = Literal["kpi", "half", "wide"]


class Body(BaseModel):
    model_config = ConfigDict(extra="ignore")


class Filters(FiltersIn):
    def clean(self) -> dict:
        return self.model_dump(exclude_none=True)


class BoardIn(Body):
    title: str = Field(max_length=120)
    description: str | None = Field(None, max_length=600)
    widgets: list[str] = Field(default_factory=list, max_length=60)


class FromTemplate(Body):
    template: str = Id
    title: str | None = Field(None, max_length=120)


class FromSentence(Body):
    sentence: str = Field(min_length=1, max_length=600)


class BoardPatch(Body):
    title: str | None = Field(None, max_length=120)
    description: str | None = Field(None, max_length=600)
    defaultPage: int | None = None


class Transfer(Body):
    to: str = Id


class PageIn(Body):
    name: str = Field("", max_length=80)
    template: str | None = Field(None, max_length=120)


class PagePatch(Body):
    name: str | None = Field(None, max_length=80)
    filters: Filters | None = None


class Move(Body):
    delta: Literal[-1, 1]


class TileIn(Body):
    widget: str = Id
    size: Size | None = None
    ownFilters: Filters | None = None


class TilePatch(Body):
    move: Literal[-1, 1] | None = None
    size: Size | None = None


class ShapeIn(Body):
    page: str = Id
    text: str = Field(min_length=1, max_length=600)


class Change(Body):
    kind: Literal["add", "change", "remove"]
    widget: str = Id
    replaces: str | None = Field(None, max_length=120)


class ApplyIn(Body):
    page: str = Id
    changes: list[Change] = Field(max_length=60)


class Place(Body):
    scope: Literal["department", "company", "group"]
    ref: str | None = Field(None, max_length=120)


class DefaultIn(Body):
    on: bool


class Reason(Body):
    reason: str | None = Field(None, max_length=300)


class VersionIn(Body):
    version: int = Field(ge=1)


class FilterSetIn(Body):
    name: str = Field(max_length=80)
    filters: Filters


class FilterSetPatch(Body):
    name: str | None = Field(None, max_length=80)
    filters: Filters | None = None


class TemplateIn(Body):
    title: str = Field(max_length=120)
    question: str | None = Field(None, max_length=300)
    shared: bool = False


class ExportIn(Body):
    page: str = Id
    format: Literal["pdf", "xlsx"] = "pdf"
    filters: Filters = Field(default_factory=Filters)


class SubscriptionIn(Body):
    cadence: Literal["daily", "weekly", "monthly"] = "weekly"
    hour: int = Field(8, ge=0, le=23)
    weekday: int | None = Field(None, ge=0, le=6)
    channels: list[Literal["app", "email", "whatsapp"]] = Field(default_factory=lambda: ["app"], max_length=3)
