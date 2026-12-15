"""Small, explicit request/response contracts shared by API and workflows."""

import re
from datetime import date
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.dashboards import CHART_KINDS, ChartSpec, DashboardSpec, TileSpec

ChartKind = Literal[CHART_KINDS]
Route = Literal["certified", "composed", "exploratory"]
Sort = Literal["value_desc", "value_asc", "dimension"]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


PAGE_PERIOD = (r"^(this_month|last_month|this_quarter|last_quarter|year_to_date|last_12_months"
               r"|all|20\d{2}(-Q[1-4]|-(0[1-9]|1[0-2]))?)$")
WHERE_KEY = re.compile(r"^where\.[a-z][a-z0-9_]{0,39}$")


class Filters(BaseModel):
    """Page filters. Business, entity and project are enforced inside the views.

    A period is a relative preset or a calendar period (2026, 2026-Q3, 2026-10). Any other
    dimension filter is a 'where.<dimension>' key, such as where.customer_segment=Investor;
    it narrows every figure whose view carries that dimension.
    """

    model_config = ConfigDict(extra="allow")

    business: str | None = Field(None, max_length=100)
    entity: str | None = Field(None, max_length=40)
    project: str | None = Field(None, max_length=40)
    period: str | None = Field(None, pattern=PAGE_PERIOD)
    date_from: date | None = None
    date_to: date | None = None
    compare: Literal["previous_period", "previous_year", "previous_load"] | None = None

    @model_validator(mode="before")
    @classmethod
    def normalize_cleared_filters(cls, values):
        # Scope-changing choices explicitly clear prior filters. Older clients
        # send empty strings; canonical API values are null, including units.
        if isinstance(values, dict):
            return {key: None if isinstance(value, str) and not value.strip() else value
                    for key, value in values.items()}
        return values

    @model_validator(mode="after")
    def valid_dates(self):
        if self.date_from and self.date_to and self.date_from > self.date_to:
            raise ValueError("date_from must not be after date_to")
        for key, value in (self.model_extra or {}).items():
            if not WHERE_KEY.match(key):
                raise ValueError(f"Unknown filter {key}.")
            values = value if isinstance(value, list) else [value]
            if value is not None and (len(values) > 20 or not all(
                    isinstance(v, str) and len(v) <= 200 for v in values)):
                raise ValueError(f"{key} takes up to 20 text values.")
        return self


class ConversationCreate(StrictModel):
    assistant_type: Literal["analytics", "reports", "dashboards"]
    title: str = Field("New conversation", min_length=1, max_length=200)


class MessageCreate(StrictModel):
    question: str = Field(min_length=1, max_length=4000)
    filters: Filters = Field(default_factory=Filters)
    # "claim" checks a statement against the ledger instead of answering a question.
    mode: Literal["ask", "claim"] = "ask"


class ReportCreate(MessageCreate):
    template_id: Literal["monthly_finance_pack", "collections_review",
                         "project_cash_exposure"] | None = None


class BriefCreate(StrictModel):
    regenerate: bool = False


class InsightCreate(StrictModel):
    target_type: Literal["metric", "chart"]
    target_id: str | None = Field(None, min_length=1, max_length=100)
    element: dict | None = None
    filters: Filters = Field(default_factory=Filters)
    question: str | None = Field(None, max_length=2000)
    publication_id: UUID | None = None

    @model_validator(mode="after")
    def one_target(self):
        if not self.target_id and not self.element:
            raise ValueError("Give target_id or element.")
        return self


class ExportCreate(StrictModel):
    format: Literal["pdf", "xlsx"] = "pdf"


class ReportExportCreate(ExportCreate):
    revision_id: UUID | None = None


class DashboardExportCreate(ExportCreate):
    revision_id: UUID | None = None
    filters: Filters | None = None


class StandardExportCreate(ExportCreate):
    filters: Filters = Field(default_factory=Filters)


class DashboardCreate(StrictModel):
    instruction: str = Field(min_length=1, max_length=2000)
    template_id: str | None = Field(None, min_length=1, max_length=60)
    filters: Filters = Field(default_factory=Filters)


class DashboardRevise(StrictModel):
    instruction: str = Field(min_length=1, max_length=2000)
    filters: Filters | None = None


class ElementRef(StrictModel):
    """A tile or chart by position: its section, and its place among that section's tiles
    or charts, as the dashboard draws them."""
    section: int = Field(ge=0, le=7)
    kind: Literal["tile", "chart"]
    index: int = Field(ge=0, le=7)


class DashboardEdit(StrictModel):
    """One direct change to one element, made on the revision the person was looking at."""
    revision_id: UUID
    element: ElementRef
    action: Literal["update", "remove", "move_earlier", "move_later"]
    tile: TileSpec | None = None
    chart: ChartSpec | None = None


class DashboardFromTemplate(StrictModel):
    """A dashboard drawn straight from a standard view, a library template or a saved template."""
    template_id: str = Field(min_length=1, max_length=60)
    title: str | None = Field(None, min_length=1, max_length=100)
    filters: Filters = Field(default_factory=Filters)


class DashboardUpdate(StrictModel):
    title: str | None = Field(None, min_length=1, max_length=100)
    saved: bool | None = None
    is_template: bool | None = None


class RouteDecision(StrictModel):
    intent: Literal["analysis", "report", "glossary", "conversation", "clarify", "unsupported",
                    "claim"]
    resolved_question: str = Field(max_length=4000)
    clarification: str | None = Field(None, max_length=1000)
    options: list[str] = Field(default_factory=list, max_length=6)


class QueryCandidate(StrictModel):
    sql: str = Field(min_length=1, max_length=10000)
    parameters: dict[str, str | int | float | bool | None] = Field(default_factory=dict)
    purpose: str = Field(max_length=300)


class ChartChoice(StrictModel):
    """A chart over an exploratory SQL result, by dataset index and column names."""

    title: str = Field(max_length=180)
    kind: ChartKind
    dataset_index: int = Field(ge=0, le=3)
    x: str | None = None
    y: list[str] = Field(default_factory=list, max_length=4)
    series: str | None = None
    line: list[str] = Field(default_factory=list, max_length=2)
    unit: str | None = None


class PlannedRequest(StrictModel):
    """A KPI request as the planner returns it, with an optional chart form."""

    measures: list[str] = Field(min_length=1, max_length=6)
    group_by: list[str] = Field(default_factory=list, max_length=3)
    filters: dict[str, list[str]] = Field(default_factory=dict)
    period: str | None = None
    sort: Sort | None = None
    limit: int | None = Field(None, ge=1, le=1000)
    chart: ChartKind | None = None
    title: str | None = Field(None, max_length=120)

    def metric_request(self):
        return self.model_dump(exclude={"chart", "title"}, exclude_none=True)


class AnalysisPlan(StrictModel):
    title: str = Field(max_length=180)
    route: Route | None = None
    clarification: str | None = None
    options: list[str] = Field(default_factory=list, max_length=6)
    requests: list[PlannedRequest] = Field(default_factory=list, max_length=4)
    queries: list[QueryCandidate] = Field(default_factory=list, max_length=4)
    charts: list[ChartChoice] = Field(default_factory=list, max_length=6)


class DashboardDraft(StrictModel):
    """A dashboard specification from the model, and what it could not build."""

    spec: DashboardSpec
    omitted: list[str] = Field(default_factory=list, max_length=8)


class Narrative(StrictModel):
    headline: str = Field(max_length=300)
    paragraphs: list[str] = Field(max_length=6)
    observations: list[str] = Field(default_factory=list, max_length=6)
    suggested_questions: list[str] = Field(default_factory=list, max_length=4)
    caveats: list[str] = Field(default_factory=list, max_length=5)
