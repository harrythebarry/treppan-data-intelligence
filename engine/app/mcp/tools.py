"""What an assistant may call. Each tool runs as the person signed in, through the same services as the app, so it answers
the figure the app answers and refuses what the app refuses. None of them writes."""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field

from app.domain import model_for
from app.formatting import format_value
from app.modules.ask import cards, egress, service
from app.modules.ask.match import Found, Missed, fitting, fold, take_period
from app.modules.ask.settings import ask_settings
from app.modules.figures import service as figures
from app.modules.figures.adapter import num
from app.modules.figures.domains import domains_of_measures, require_measures, rows_open
from app.platform.actor import DOMAINS, Actor
from app.platform.errors import DataError
from app.semantic_model import MetricRequest, is_period, measure_states, run_request

PERIOD = ("Optional. this_month, last_month, this_quarter, last_quarter, year_to_date, last_12_months, or a calendar period "
          "such as 2026, 2026-Q3 or 2026-10. A balance stands at the load date.")
PLACE = "Optional. A company or project by name. Left out: everything this person has access to."


class Args(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ListKpis(Args):
    domain: Literal[tuple(DOMAINS)] | None = Field(None, description="Only the KPIs of one domain.")  # type: ignore[valid-type]


class ReadFigure(Args):
    kpi: str = Field(max_length=60, description="A KPI id from list_kpis.")
    slice: str | None = Field(None, max_length=120, description=PLACE)
    period: str | None = Field(None, max_length=40, description=PERIOD)


class QueryKpi(Args):
    kpis: list[str] = Field(min_length=1, max_length=6, description="KPI ids from list_kpis.")
    by: list[str] = Field(default_factory=list, max_length=3,
                          description="Dimensions to break down by, such as project, business, month or ageing_bucket.")
    slice: str | None = Field(None, max_length=120, description=PLACE)
    where: dict[str, list[str]] = Field(default_factory=dict, max_length=6,
                                        description="Other dimension filters, such as {\"ageing_bucket\": [\"90+\"]}.")
    period: str | None = Field(None, max_length=40, description=PERIOD)
    limit: int = Field(50, ge=1, le=200)


class ReadEvidence(Args):
    kpi: str = Field(max_length=60, description="A KPI id from list_kpis.")
    slice: str | None = Field(None, max_length=120, description=PLACE)


class Ask(Args):
    question: str = Field(min_length=1, max_length=500, description="One question about the finance data.")


class ReadAnswer(Args):
    id: str = Field(pattern="^[a-z]{26}$", description="The id an earlier `ask` answered.")


def _measure(kpi: str):
    pub = figures.active_load()
    measures = model_for(pub["semantic_version"]).measures
    if kpi not in measures:
        raise DataError("not_found", "That figure is not in the catalogue. Use list_kpis.")
    return pub, measures[kpi]


def _as_id(period: str | None, as_of) -> str | None:
    """A period as answers write it ("Last month", "Q3 2026", "October 2026 to date"), as the id the catalogue takes."""
    if not (period or "").strip():
        return None
    short = re.sub(r"\W+", "_", period.strip().lower())
    for name in (period.strip(), short):
        if is_period(name):
            return name
    words = fold(period)
    left, found = take_period(words if words == "year to date" else words.removesuffix(" to date"), as_of)
    if len(found) != 1 or left.replace("|", " ").split():
        raise DataError("invalid", "That is not a period. Use last_month, year_to_date, 2026-Q3 or 2026-10, for example.")
    return found[0]


def _period(measure, period: str | None, pub) -> str | None:
    found = fitting(measure, _as_id(period, pub["as_of"]), pub["as_of"])
    if isinstance(found, Missed):
        raise DataError("invalid", f"{measure['label']} is not kept for that period.")
    return found


def list_kpis(actor: Actor, args: ListKpis, seen: dict) -> dict:
    keep = ("id", "label", "domain", "unit", "kind", "owner", "definition", "signoff", "visible")
    return {"kpis": [{k: m[k] for k in keep} for m in figures.kpis(actor) if args.domain in (None, m["domain"])]}


def read_figure(actor: Actor, args: ReadFigure, seen: dict) -> dict:
    pub, measure = _measure(args.kpi)
    seen["kpi"] = args.kpi
    name, _, _ = figures.locate(pub, args.slice)
    seen["slice"] = name
    made = service.certified(actor, "", Found(args.kpi, name, _period(measure, args.period, pub)), tile=False)
    card = made["card"]
    return {k: card[k] for k in ("label", "title", "value", "note", "kpi", "slice", "period", "asOf", "figure", "signoff",
                                 "source", "spoken", "within") if card.get(k) is not None}


def query_kpi(actor: Actor, args: QueryKpi, seen: dict) -> dict:
    pub = figures.active_load()
    model = model_for(pub["semantic_version"])
    measures = [_measure(k)[1] for k in args.kpis]
    seen["kpi"] = args.kpis
    if unknown := [d for d in (*args.by, *args.where) if d not in model.dimensions]:
        raise DataError("invalid", f"{len(unknown)} of those dimensions are not in the catalogue. These are: "
                                   f"{', '.join(model.dimensions)}.")
    seen["by"] = args.by
    if {"business", "entity", "project"} & set(args.where):
        raise DataError("invalid", "Name a company or project in `slice`, not in `where`.")
    require_measures(actor, args.kpis)
    rows = rows_open(actor, domains_of_measures(args.kpis))
    name, page = figures.resolve_slice(actor, pub, args.slice, rows)
    seen["slice"] = name
    periods = {_period(m, args.period, pub) for m in measures} - {None}
    if len(periods) > 1:
        raise DataError("invalid", "Those figures are not kept for one same period. Ask for them one at a time.")
    over_time = {"month", "quarter", "due_month", "due_week"} & set(args.by)
    period = periods.pop() if periods else "last_12_months" if over_time else "year_to_date"
    if all(m["kind"] == "balance" for m in measures) and not over_time and not args.period:
        period = None
    data = run_request(pub, MetricRequest(measures=args.kpis, group_by=args.by, filters=args.where, period=period,
                                          limit=args.limit), page)
    if data["not_filtered_by"]:
        raise DataError("invalid", f"These figures cannot be cut to {name}.")
    meta, states, figures_of = data["column_metadata"], measure_states(pub), {k.lower() for k in args.kpis}
    return {"label": cards.LABELS["certified" if len(args.kpis) == 1 and not args.by and not args.where else "composed"],
            "slice": name, "period": data["period"].get("label"), "asOf": data["as_of"],
            "columns": [{"id": c, "label": meta[c].get("label") or c, "unit": meta[c].get("unit")} for c in data["columns"]],
            "rows": [{c: num(r[c]) if c in figures_of else None if r[c] is None else str(r[c]) for c in data["columns"]}
                     for r in data["rows"]],
            "text": [[format_value(r[c], meta[c], c) for c in data["columns"]] for r in data["rows"]],
            "truncated": data["truncated"],
            "signoff": {k: states[k]["label"] for k in args.kpis},
            **({"within": sorted({g.business for g in rows})} if name == figures.GROUP and rows != "*" else {})}


def read_evidence(actor: Actor, args: ReadEvidence, seen: dict) -> dict:
    pub, _ = _measure(args.kpi)
    seen["kpi"] = args.kpi
    name, _, _ = figures.locate(pub, args.slice)
    seen["slice"] = name
    found = figures.figure_evidence(actor, args.kpi, name)
    return {k: found[k] for k in ("slice", "definition", "formula", "signoff", "signedOffBy", "figure", "transactions", "around",
                                  "hiddenCount", "load") if k in found} | {"label": found["kpi"]["label"]}


def _answer(card: dict) -> dict:
    return {**{k: v for k, v in card.items() if k not in ("widget", "load")}, "reference": cards.reference(card)}


def ask(actor: Actor, args: Ask, seen: dict) -> dict:
    row = service.ask(actor, args.question, key=f"mcp-{uuid4().hex}", channel="mcp")
    seen["answer"] = row["id"]
    card = service.wait(actor, row, ask_settings().wait_seconds)
    if card is None:
        return {"status": "working", "id": row["id"], "next": "Call read_answer with this id in a few seconds."}
    seen.update({k: card[k] for k in ("kpi", "slice", "route") if card.get(k)})
    return _answer(card)


def read_answer(actor: Actor, args: ReadAnswer, seen: dict) -> dict:
    card = service.answer(actor, args.id)
    seen["answer"] = args.id
    return _answer(card) if card else {"status": "working", "id": args.id}


@dataclass(frozen=True)
class Tool:
    run: Callable[[Actor, BaseModel, dict], dict]
    args: type[BaseModel]
    title: str
    description: str
    figures: bool = True                # whether what it answers can hold a figure


TOOLS: dict[str, Tool] = {
    "list_kpis": Tool(list_kpis, ListKpis, "List KPIs",
                      "The KPI catalogue: what each figure means, its unit, owner and sign-off, and whether this person may "
                      "see it. No figures.", figures=False),
    "read_figure": Tool(read_figure, ReadFigure, "Read a figure",
                        "One KPI for one place and period, with how it moved, its sign-off and its source. The same figure the "
                        "app shows this person."),
    "query_kpi": Tool(query_kpi, QueryKpi, "Query KPIs",
                      "KPIs broken down by project, company, month, age and so on. Values are computed by the catalogue's own "
                      "definitions."),
    "read_evidence": Tool(read_evidence, ReadEvidence, "Read evidence",
                          "What stands behind a figure: its definition, sign-off and largest transactions, cut to this "
                          "person's access."),
    "ask": Tool(ask, Ask, "Ask the data",
                "A question in plain words. Answers one card, labelled Certified, Composed or Exploratory. Show the card as it "
                "is, with its label and source; do not restate its figures."),
    "read_answer": Tool(read_answer, ReadAnswer, "Read an answer", "An answer this person asked for earlier, by its id."),
}


def check_open(tool: Tool) -> None:
    """Figures may go to an assistant only where the model rule allows it."""
    if tool.figures:
        egress.check_assistant()
