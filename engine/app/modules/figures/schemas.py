"""Request bodies of the figures routes (camelCase as the app sends them)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class FiltersIn(BaseModel):
    """The app's Filters: period, company, project and a cross-filter, and the comparison."""

    model_config = ConfigDict(extra="ignore")
    period: str | None = Field(None, max_length=40)
    company: str | None = Field(None, max_length=120)
    project: str | None = Field(None, max_length=120)
    cross: str | None = Field(None, max_length=120)
    compare: Literal["last_year"] | None = None
