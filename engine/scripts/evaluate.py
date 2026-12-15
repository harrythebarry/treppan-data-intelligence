"""Evaluate Ask on a file of questions: the forty in context/evaluation.yaml, or finance's own (--file).

    uv run python -m scripts.evaluate                       code only: every expected request runs, and the certified
                                                            route answers what it can. No model is called.
    uv run python -m scripts.evaluate --ai                  as a person would be answered: code first, and the configured
                                                            endpoint for the rest. Billable on a hosted endpoint.
    uv run python -m scripts.evaluate --ai --all            every question to the endpoint, to measure the model alone
    ... --file finance-questions.yaml --out report.json     another set, another report

The endpoint is the one Ask uses (app/ai.py), behind the same rule (app/modules/ask/egress.py): on real data only the
gateway's approved local model is asked, and the run stops before the first question when the rule says no.

A question: {id, question, route: certified|composed|exploratory, request: {measures, filters, group_by, period}}, or `sql`
for an exploratory one, or `intent: unsupported|glossary`. `value` is the figure finance signed for that question; without
it the expected request is computed on the active load. The report says, for each, whether the KPI, the filters and the
figure were right and the label was honest. It holds ids and verdicts, never a question, a name or a figure.
"""

from __future__ import annotations

import argparse
import json
import time
from collections import Counter
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

import yaml

QUESTIONS = Path("context/evaluation.yaml")
ROUTES = ("certified", "composed", "exploratory")
CHECKS = ("label_ok", "kpi_ok", "filters_ok", "breakdown_ok", "period_ok", "figure_ok")


def questions(path: Path = QUESTIONS) -> list[dict]:
    """The set, checked: a question that cannot be scored is an error, not a pass."""
    items = yaml.safe_load(path.read_text(encoding="utf-8"))["questions"]
    for number, q in enumerate(items, 1):
        at = q.get("id") or f"number {number}"
        if not q.get("id") or not q.get("question"):
            raise SystemExit(f"Question {at}: give it an id and a question.")
        if q.get("route") not in ROUTES and q.get("intent") not in ("unsupported", "glossary"):
            raise SystemExit(f"Question {at}: name its route, or its intent.")
        if q.get("route") and not (q.get("request") or q.get("sql")):
            raise SystemExit(f"Question {at}: give the request or the query that answers it.")
    if repeated := [i for i, n in Counter(q["id"] for q in items).items() if n > 1]:
        raise SystemExit(f"The same id twice: {', '.join(repeated)}.")
    return items


# -- comparing -------------------------------------------------------------------------------------
def number(value) -> Decimal | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        return round(Decimal(str(value)), 2)
    except InvalidOperation:
        return None


def filters_of(request: dict) -> dict:
    """Filters as sets, so that one value and a list of one are the same."""
    return {k: {str(x).casefold() for x in (v if isinstance(v, list) else [v])} for k, v in (request.get("filters") or {}).items()}


def rows_of(dataset: dict, measures: list[str]) -> Counter:
    """Rows as comparable dimension values and figures, in any order."""
    figures = [m.lower() for m in measures]
    columns = [c for c in dataset["columns"] if c not in figures]
    return Counter((tuple(str(r.get(c)) for c in columns), tuple(number(r.get(f)) for f in figures)) for r in dataset["rows"])


def same_figures(found: list[dict], expected: dict) -> bool:
    """An exploratory answer is right when one of its tables holds the expected figures: the last numeric column of the
    expected query, row for row, whatever the columns are called and however they are ordered."""
    numeric = [c for c in expected["columns"] if any(number(r.get(c)) is not None for r in expected["rows"])]
    if not numeric:
        return False
    want = Counter(number(r.get(numeric[-1])) for r in expected["rows"])
    return any(Counter(number(r.get(c)) for r in d["rows"]) == want for d in found for c in d["columns"])


def scored(item: dict, got: dict, expected: dict | None, figures: dict | None) -> dict:
    """One question's verdicts. `got`: {route, request?, datasets?, value?}; `figures`: the dataset its request gives."""
    want_route = item.get("route") or item["intent"]
    out = {"id": item["id"], "expected": want_route, "route": got["route"], "label_ok": got["route"] == want_route}
    wanted = item.get("request")
    if wanted:
        asked = got.get("request") or {}
        out["kpi_ok"] = set(asked.get("measures") or []) == set(wanted["measures"])
        out["filters_ok"] = filters_of(asked) == filters_of(wanted)
        out["breakdown_ok"] = list(asked.get("group_by") or []) == list(wanted.get("group_by") or [])
        if wanted.get("period"):
            out["period_ok"] = asked.get("period") == wanted["period"]
        right = out["kpi_ok"] and figures is not None and expected is not None
        if "value" in item:
            out["figure_ok"] = number(got.get("value")) == number(item["value"])
        else:
            out["figure_ok"] = bool(right and rows_of(figures, wanted["measures"]) == rows_of(expected, wanted["measures"]))
    elif item.get("sql"):
        out["figure_ok"] = same_figures(got.get("datasets") or [], expected)
    return out


def summary(results: list[dict]) -> dict:
    """Right out of asked, for each check and each kind of question."""
    def of(rows):
        return {c: f"{sum(bool(r[c]) for r in rows if c in r)}/{sum(c in r for r in rows)}" for c in CHECKS
                if any(c in r for r in rows)}
    kinds = dict.fromkeys(r["expected"] for r in results)
    return {"all": of(results), **{k: of([r for r in results if r["expected"] == k]) for k in kinds}}


# -- answering ------------------------------------------------------------------------------------------
def expected_dataset(pub, item: dict) -> dict | None:
    from app.query import execute_query
    from app.semantic_model import MetricRequest, run_request

    if item.get("request"):
        return run_request(pub, MetricRequest.model_validate(item["request"]))
    if item.get("sql"):
        return execute_query(item["sql"], item.get("parameters", {}), pub, route="exploratory")
    return None


def offline(pub, items: list[dict]) -> list[dict]:
    """Whether the set itself holds: every expected request compiles and every expected query passes the guard and runs."""
    from app.errors import ServiceError

    results = []
    for item in items:
        try:
            dataset = expected_dataset(pub, item)
            results.append({"id": item["id"], "ok": True, "rows": dataset["row_count"] if dataset else None})
        except ServiceError as error:
            results.append({"id": item["id"], "ok": False, "error": error.message})
    return results


def score(pub, item: dict, result: dict) -> dict:
    """A planner's raw result against the expected request: its route, its KPIs, its breakdown and its figures."""
    from app.semantic_model import MetricRequest, run_request

    route, expected = result.get("route") or result.get("type"), item.get("route") or item.get("intent")
    entry = {"id": item["id"], "expected_route": expected, "route": route, "route_ok": route == expected,
             "status": result.get("status")}
    if not (wanted := item.get("request")):
        return entry
    actual = (result.get("requests") or [{}])[0]
    entry["measures_ok"] = set(actual.get("measures", [])) == set(wanted["measures"])
    entry["group_by_ok"] = list(actual.get("group_by", [])) == list(wanted.get("group_by", []))
    if entry["measures_ok"] and entry["group_by_ok"]:
        mine = run_request(pub, MetricRequest.model_validate(actual))
        entry["value_ok"] = rows_of(mine, wanted["measures"]) == rows_of(expected_dataset(pub, item), wanted["measures"])
    return entry


def by_code(actor, pub, question: str) -> dict | None:
    """The certified route's answer, or None when code cannot place the question."""
    from app.capabilities import capability_boundary
    from app.modules.ask import service

    card = service.by_code(actor, question)
    if card is None:
        return {"route": "unsupported"} if capability_boundary(question) else None
    if card["kind"] == "definition":
        return {"route": "glossary"}
    place = service.place_filter(pub, card["slice"])
    return {"route": card["route"], "value": card["figure"]["value"], "signed_off": card["signoff"]["state"] == "certified",
            "request": {"measures": [card["kpi"]], "filters": place, "period": card["asked_period"]}}


def by_model(pub, question: str) -> dict:
    """The configured endpoint's answer, through Ask's own planner and its egress rule."""
    from app.ai import AzureModels
    from app.workflows import run_analysis

    model, started = AzureModels(), time.monotonic()
    result = run_analysis(question, "analytics", pub, {}, None, model, lambda *args, **kwargs: None)
    cards = result.get("cards") or []
    return {"route": result.get("route") or result.get("type"), "request": (result.get("requests") or [{}])[0],
            "datasets": result.get("datasets") or [], "value": cards[0]["value"] if len(cards) == 1 else None,
            "calls": model.calls, "seconds": round(time.monotonic() - started, 1)}


def evaluate(items: list[dict], ai: bool, everything: bool) -> list[dict]:
    from app.db import publication
    from app.errors import ServiceError
    from app.platform.actor import acting_as, system_actor
    from app.semantic_model import MetricRequest, run_request

    actor, results = system_actor("system:schedule"), []
    with acting_as(actor):
        pub = publication()
        for item in items:
            try:
                expected = expected_dataset(pub, item)
                got = None if ai and everything else by_code(actor, pub, item["question"])
                answered_by = "code"
                if got is None and ai:
                    got, answered_by = by_model(pub, item["question"]), "model"
                if got is None:
                    results.append({"id": item["id"], "expected": item.get("route") or item["intent"], "answered_by": "nobody"})
                    continue
                request = got.get("request") if item.get("request") else None
                figures = run_request(pub, MetricRequest.model_validate(request)) if request and request.get("measures") else None
                entry = scored(item, got, expected, figures)
                entry.update({k: got[k] for k in ("signed_off", "calls", "seconds") if k in got}, answered_by=answered_by)
            except ServiceError as error:
                entry = {"id": item["id"], "expected": item.get("route") or item["intent"], "answered_by": "error",
                         "error": error.code, "label_ok": False}
            print(json.dumps(entry), flush=True)
            results.append(entry)
    return results


def main(arguments: list[str] | None = None) -> None:
    from app.config import settings
    from app.db import publication
    from app.modules import load_modules
    from app.modules.ask import egress

    parser = argparse.ArgumentParser(description="Evaluate Ask on a file of questions.")
    parser.add_argument("--file", type=Path, default=QUESTIONS)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--ai", action="store_true", help="ask the configured endpoint what code cannot place (may be billed)")
    parser.add_argument("--all", action="store_true", help="with --ai: ask the endpoint every question")
    args = parser.parse_args(arguments)
    if settings().app_env == "test":
        raise SystemExit("The evaluation does not run in tests.")
    items = questions(args.file)
    load_modules()
    if args.ai:
        if not settings().chat_configured:
            raise SystemExit("No model is configured.")
        egress.check("chat")            # the same rule as every send, before the first question
    results = evaluate(items, args.ai, args.all)
    unanswered = [r["id"] for r in results if r["answered_by"] == "nobody"]
    wrong = [r["id"] for r in results if r["answered_by"] != "nobody" and not all(r[c] for c in CHECKS if c in r)]
    report = {"mode": "ai" if args.ai else "code", "endpoint": settings().model_endpoint_label if args.ai else None,
              "questions": len(items), "load": str(publication()["as_of"]), "summary": summary([r for r in results if "label_ok" in r]),
              "answered_by": dict(Counter(r["answered_by"] for r in results)), "unanswered": unanswered, "wrong": wrong,
              "results": results, "finished_at": datetime.now(UTC).isoformat()}
    path = args.out or Path("artifacts/test-results") / f"evaluation_{report['mode']}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, indent=2, default=str), encoding="utf-8")
    print(json.dumps({k: report[k] for k in ("mode", "questions", "answered_by", "summary", "unanswered", "wrong")}, indent=1))
    if wrong:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
