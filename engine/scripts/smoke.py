"""Check a running backend. Deterministic by default; --ai runs real, billable model workflows.

Usage: uv run python -m scripts.smoke [--base-url http://127.0.0.1:8000/api/v1] [--ai]
No test doubles: the --ai checks call the configured model endpoint.
"""

import argparse
import json
import time
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

import httpx


def wait_until_ready(client: httpx.Client, timeout: float = 60):
    """Retry startup-only reads; never retry a workflow submission here."""
    deadline = time.monotonic() + timeout
    last_problem = "API has not responded"
    while time.monotonic() < deadline:
        try:
            response = client.get("health/ready", timeout=3)
            if response.is_success:
                return
            if response.status_code < 500:
                response.raise_for_status()
            last_problem = f"readiness returned HTTP {response.status_code}"
        except httpx.TransportError as exc:
            last_problem = type(exc).__name__
        time.sleep(min(1, max(0, deadline - time.monotonic())))
    raise RuntimeError(
        f"API was not ready within {timeout:g}s ({last_problem}). "
        "Start it with `make api` (and the worker with `make worker`) and read its log.")


class Smoke:
    def __init__(self, client):
        self.client, self.checks = client, []

    def call(self, method, path, body=None, persona=None, expect=None):
        headers = {"X-Syncra-Persona": persona} if persona else {}
        response = self.client.request(method, path, json=body, headers=headers)
        if expect is not None:
            if response.status_code != expect:
                raise RuntimeError(f"{method} {path}: expected {expect}, got "
                                   f"{response.status_code} {response.text[:300]}")
            return response
        response.raise_for_status()
        return response.json()

    def passed(self, name):
        self.checks.append(name)
        print("ok", name, flush=True)

    def job(self, accepted, persona=None, allow_clarification=False):
        deadline = time.monotonic() + 240
        while time.monotonic() < deadline:
            job = self.call("GET", "jobs/" + accepted["job_id"], persona=persona)
            if job["status"] == "succeeded" or (
                    allow_clarification and job["status"] == "needs_clarification"):
                return job["result"]
            if job["status"] in ("failed", "needs_clarification"):
                raise RuntimeError(f"Job {job['id']}: {job['status']}; "
                                   f"{job.get('error') or job.get('result')}")
            time.sleep(1)
        raise RuntimeError("Job did not finish within four minutes. Is the worker running?")


def deterministic(smoke, status):
    call = smoke.call
    assert status["sample"] and status["as_of"], "the active load is not marked"
    smoke.passed("data_status")
    me = call("GET", "me")
    assert me["person"]["id"] == "cfo" and len(me["people"]) >= 2
    call("GET", "me", persona="nobody", expect=400)
    smoke.passed("personas")
    filters = call("GET", "filters")
    limited = call("GET", "filters", persona="hospitality_head")
    assert len(limited["businesses"]) < len(filters["businesses"])
    smoke.passed("access_by_business")
    catalogue = call("GET", "catalog")
    assert len(catalogue["measures"]) >= 40 and all(m["signoff"] for m in catalogue["measures"])
    smoke.passed("catalogue")
    templates = call("GET", "dashboards/templates")["templates"]
    for template in templates:
        view = call("GET", f"dashboards/standard/{template['id']}")
        assert view["sections"] and view["provenance"]["sample"]
    smoke.passed(f"standard_views_{len(templates)}")
    tile = call("POST", "elements/render", {"kind": "tile", "element": {"measure": "AR_OPEN"},
                                            "filters": {}})
    drilled = call("POST", "drill", {"measure": "AR_OVERDUE", "breakdown": "project",
                                     "limit": 5})
    assert tile["value"] is not None and drilled["breakdown"]["rows"]
    smoke.passed("tile_and_drill")
    loads = call("GET", "loads")["loads"]
    assert any(load["active"] for load in loads)
    call("GET", "controls")
    call("GET", "watch")
    smoke.passed("loads_controls_watch")
    for path in ("pins", "alerts", "tasks", "rooms", "dashboards", "report-templates",
                 "exports", "conversations", "profile"):
        call("GET", path)
    assert call("GET", "profile")["organization"] == "Fakhruddin Properties"
    smoke.passed("workspace_lists")
    if not status["ai"]["chat_configured"]:
        conversation = call("POST", "conversations", {"assistant_type": "analytics",
                                                      "title": "Smoke check"})
        response = call("POST", f"conversations/{conversation['id']}/messages",
                        {"question": "What is our cash balance?"}, expect=503)
        assert response.json()["error"]["code"] == "model_unavailable"
        call("POST", "dashboards", {"instruction": "Receivables by project"}, expect=503)
        call("DELETE", f"conversations/{conversation['id']}")
        smoke.passed("model_endpoints_refuse_without_a_model")


def live(smoke, status):
    """Real model workflows. Every check here calls the configured model endpoint."""
    call, job = smoke.call, smoke.job
    if not status["ai"]["chat_configured"]:
        raise RuntimeError("No model is configured. Set ANTHROPIC_API_KEY (or MODEL_* for an "
                           "OpenAI-compatible endpoint) in .env and restart the API and the "
                           "worker.")
    conversation = call("POST", "conversations", {"assistant_type": "analytics",
                                                  "title": "Smoke check"})
    ask = f"conversations/{conversation['id']}/messages"
    answer = job(call("POST", ask, {"question": "What are receivables outstanding?"}))
    expected = call("POST", "elements/render", {"kind": "tile",
                                                "element": {"measure": "AR_OPEN"},
                                                "filters": {}})["value"]
    assert answer["route"] == "certified", answer.get("route")
    assert Decimal(answer["cards"][0]["value"]) == Decimal(expected)
    smoke.passed("live_certified_answer")
    ranked = job(call("POST", ask, {"question": "Which project should I worry about on cash?"}))
    assert ranked["route"] in ("composed", "exploratory") and ranked["charts"]
    smoke.passed("live_followup_" + ranked["route"])
    created = call("POST", "dashboards", {
        "instruction": "Receivables for the Development business by project, show what is "
                       "over 90 days, and add collections against plan by month",
        "template_id": "receivables", "filters": {}})
    built = job(created)
    assert built["rendered"]["sections"]
    revised = job(call("POST", f"dashboards/{built['dashboard_id']}/revisions",
                       {"instruction": "Make the ageing chart a table"}))
    assert revised["revision"] == 2
    smoke.passed("live_dashboard_from_prompt")
    for fmt in ("pdf", "xlsx"):
        exported = job(call("POST", f"dashboards/{built['dashboard_id']}/exports",
                            {"format": fmt}))
        download = smoke.client.get(exported["download_url"].removeprefix("/api/v1/"))
        download.raise_for_status()
        assert download.content[:4] in (b"%PDF", b"PK\x03\x04")
    smoke.passed("live_dashboard_exports")
    accepted = call("POST", "briefs/daily", {"regenerate": False})
    if "job_id" in accepted:
        job(accepted)
    assert call("POST", "briefs/daily", {"regenerate": False})["cached"]
    smoke.passed("live_brief")
    job(call("POST", "insights", {"target_type": "metric", "target_id": "AR_OVERDUE",
                                  "filters": {}}))
    job(call("POST", "insights", {"target_type": "chart",
                                  "target_id": "overview.result_by_business", "filters": {}}))
    smoke.passed("live_insights")
    report = job(call("POST", "reports", {"question": "Prepare the collections review",
                                          "template_id": "collections_review", "filters": {}}))
    job(call("POST", f"reports/{report['report_id']}/exports", {"format": "xlsx"}))
    smoke.passed("live_report_and_excel")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://127.0.0.1:8000/api/v1")
    parser.add_argument("--startup-timeout", type=float, default=60)
    parser.add_argument("--ai", action="store_true",
                        help="Run real model workflows (billable; needs a key and a worker).")
    args = parser.parse_args()
    # Local verification must not send localhost requests through a system HTTP proxy.
    client = httpx.Client(base_url=args.base_url.rstrip("/") + "/", timeout=60, trust_env=False)
    print("Waiting for API readiness...", flush=True)
    wait_until_ready(client, args.startup_timeout)
    smoke = Smoke(client)
    status = smoke.call("GET", "data/status")
    deterministic(smoke, status)
    if args.ai:
        live(smoke, status)
    report = {"checked_at": datetime.now(timezone.utc).isoformat(), "base_url": args.base_url,
              "checks_passed": smoke.checks, "chat_configured": status["ai"]["chat_configured"],
              "live_ai_verified": args.ai, "as_of": status["as_of"]}
    target = Path("artifacts/test-results")
    target.mkdir(parents=True, exist_ok=True)
    (target / "runtime_smoke.json").write_text(json.dumps(report, indent=2))
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    try:
        main()
    except (RuntimeError, AssertionError, httpx.HTTPError) as exc:
        raise SystemExit(f"Smoke check failed: {exc!r}") from None
