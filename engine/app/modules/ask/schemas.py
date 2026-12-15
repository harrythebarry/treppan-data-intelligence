"""What Ask takes. Unknown fields are refused, and nothing sent is repeated in an error."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

ID = r"^[\w.:\-]{1,120}$"


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class PageFilters(Strict):
    """The page's filters, as the app's `Filters`."""
    period: str | None = Field(None, max_length=40)
    company: str | None = Field(None, max_length=120)
    project: str | None = Field(None, max_length=120)
    cross: str | None = Field(None, max_length=200)
    compare: str | None = Field(None, max_length=20)


class AskContext(Strict):
    """Where the question was asked: it lends the figure, the place and the period the words leave out."""
    board: str | None = Field(None, pattern=ID)
    widget: str | None = Field(None, pattern=ID)
    room: str | None = Field(None, pattern=ID)
    case: str | None = Field(None, pattern=ID)
    filters: PageFilters | None = None


class AskIn(Strict):
    question: str = Field(min_length=1, max_length=500)
    context: AskContext | None = None


class SentenceIn(Strict):
    sentence: str = Field(min_length=1, max_length=500)
