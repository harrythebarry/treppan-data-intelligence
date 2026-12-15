"""Evaluate Ask on the forty finance questions in context/evaluation.yaml.

Offline (default): every expected KPI request compiles and runs on the active load, and every
expected exploratory query passes the guard and runs. No model is called.

--ai: the real model answers each question (needs a configured endpoint; billable). Route,
measure choice and figure are scored separately, because a wrong KPI choice gives a correct
figure for the wrong question.
"""

import argparse
import json
import time
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

import yaml

from app.db import publication
from app.errors import ServiceError
from app.query import execute_query
from app.semantic_model import MetricRequest, run_request

QUESTIONS = Path("context/evaluation.yaml")


def questions():
    return yaml.safe_load(QUESTIONS.read_text())["questions"]


def expected_dataset(pub, item):
    if "request" in item:
        return run_request(pub, MetricRequest.model_validate(item["request"]))
    if "sql" in item:
        return execute_query(item["sql"], item.get("parameters", {}), pub, route="exploratory")
    return None


def rows_of(dataset, measures):
    """Rows as comparable tuples of dimension values and figures."""
    columns = [c for c in dataset["columns"] if c not in [m.lower() for m in measures]]
    return sorted(
        (tuple(str(r.get(c)) for c in columns),
         tuple(str(Decimal(str(r[m.lower()]))) if r.get(m.lower()) is not None else None
               for m in measures))
        for r in dataset["rows"])


def offline(pub, items):
    results = []
    for item in items:
        try:
            dataset = expected_dataset(pub, item)
            results.append({"id": item["id"], "ok": True,
                            "rows": dataset["row_count"] if dataset else None})
        except ServiceError as error:
            results.append({"id": item["id"], "ok": False, "error": error.message})
    return results


def score(pub, item, result):
    route = result.get("route") or result.get("type")
    expected = item.get("route") or item.get("intent")
    entry = {"id": item["id"], "expected_route": expected, "route": route,
             "route_ok": route == expected, "status": result.get("status")}
    if "request" not in item:
        return entry
    wanted = item["request"]
    actual = (result.get("requests") or [{}])[0]
    entry["measures_ok"] = set(actual.get("measures", [])) == set(wanted["measures"])
    entry["group_by_ok"] = list(actual.get("group_by", [])) == list(wanted.get("group_by", []))
    if entry["measures_ok"] and entry["group_by_ok"]:
        measures = wanted["measures"]
        mine = run_request(pub, MetricRequest.model_validate(actual))
        entry["value_ok"] = rows_of(mine, measures) == rows_of(
            expected_dataset(pub, item), measures)
    return entry


def live(pub, items):
    from app.ai import AzureModels
    from app.workflows import run_analysis

    results = []
    for item in items:
        model, started = AzureModels(), time.monotonic()
        try:
            result = run_analysis(item["question"], "analytics", pub, {}, None, model,
                                  lambda *args, **kwargs: None)
            entry = score(pub, item, result)
        except ServiceError as error:
            entry = {"id": item["id"], "route_ok": False, "error": error.code}
        entry.update(seconds=round(time.monotonic() - started, 1), calls=model.calls)
        print(json.dumps(entry), flush=True)
        results.append(entry)
    return results


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--ai", action="store_true",
                        help="Ask the real model every question (billable; needs a key).")
    args = parser.parse_args()
    pub = publication()
    items = questions()
    results = live(pub, items) if args.ai else offline(pub, items)
    keys = ("ok",) if not args.ai else ("route_ok", "measures_ok", "group_by_ok", "value_ok")
    summary = {key: f"{sum(bool(r.get(key)) for r in results if key in r)}/"
                    f"{sum(key in r for r in results)}" for key in keys}
    report = {"mode": "ai" if args.ai else "offline", "questions": len(items),
              "load": str(pub["as_of"]), "summary": summary, "results": results,
              "finished_at": datetime.now(timezone.utc).isoformat()}
    path = Path("artifacts/test-results") / f"evaluation_{report['mode']}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, indent=2, default=str))
    print(json.dumps(summary))
    failed = [r["id"] for r in results if not r.get("ok", r.get("route_ok"))]
    if failed:
        raise SystemExit(f"Failed: {', '.join(failed)}")


if __name__ == "__main__":
    main()
