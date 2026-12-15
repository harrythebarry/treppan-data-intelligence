"""Startup checks tolerate a restarting API; the evaluation set runs on the ledger."""

import httpx
import pytest

from scripts.smoke import wait_until_ready


def test_readiness_retries_disconnect_and_unready_response(monkeypatch):
    attempts = []

    def handler(request):
        attempts.append(request)
        if len(attempts) == 1:
            raise httpx.RemoteProtocolError("Server restarting", request=request)
        return httpx.Response(503 if len(attempts) == 2 else 200)

    monkeypatch.setattr("scripts.smoke.time.sleep", lambda seconds: None)
    with httpx.Client(base_url="http://localhost/api/v1/",
                      transport=httpx.MockTransport(handler)) as client:
        wait_until_ready(client)
    assert len(attempts) == 3
    assert all(r.method == "GET" and r.url.path == "/api/v1/health/ready" for r in attempts)


def test_readiness_fails_with_actionable_timeout():
    with httpx.Client(base_url="http://localhost/") as client:
        with pytest.raises(RuntimeError, match="make api"):
            wait_until_ready(client, timeout=0)


def test_readiness_does_not_hide_wrong_route():
    with httpx.Client(base_url="http://localhost/",
                      transport=httpx.MockTransport(lambda request: httpx.Response(404))) as client:
        with pytest.raises(httpx.HTTPStatusError):
            wait_until_ready(client)


def test_every_evaluation_question_compiles_and_runs(client):
    from app.db import publication
    from scripts.evaluate import offline, questions

    items = questions()
    assert len(items) == 40
    assert {i.get("route") or i.get("intent") for i in items} == {
        "certified", "composed", "exploratory", "unsupported", "glossary"}
    results = offline(publication(), items)
    assert [r for r in results if not r["ok"]] == []
    for item in items:
        request = item.get("request")
        if request:
            certified = len(request["measures"]) == 1 and not request.get("group_by")
            assert (item["route"] == "certified") == certified, item["id"]


def test_evaluation_scores_route_measures_and_figure(client):
    from app.db import publication
    from scripts.evaluate import questions, score

    item = next(i for i in questions() if i["id"] == "Q21")
    answer = {"route": "composed", "requests": [dict(item["request"])], "status": "succeeded"}
    assert score(publication(), item, answer) | {} == {
        "id": "Q21", "expected_route": "composed", "route": "composed", "route_ok": True,
        "status": "succeeded", "measures_ok": True, "group_by_ok": True, "value_ok": True}
    wrong = {"route": "composed", "requests": [{"measures": ["AR_OPEN"],
                                                "group_by": ["project"]}]}
    assert score(publication(), item, wrong)["measures_ok"] is False
