"""The finance brief and insights on one figure or chart."""

from decimal import Decimal
from uuid import uuid4

from app.db import publication
from app.jobs import claim, get_job
from app.semantic_model import measure_value
from app.worker import handle
from tests.conftest import SOURCES
from tests.fakes import FakeModels

P = "/api/v1"


def complete(client, accepted, model=None):
    assert accepted.status_code == 202, accepted.text
    job = claim()
    assert str(job["id"]) == accepted.json()["job_id"]
    handle(job, model or FakeModels())
    row = get_job(job["id"])
    assert row["status"] == "succeeded", row["error"]
    return row["result"]


def test_brief_carries_figures_charts_controls_and_attention(client, loads):
    client.post(f"{P}/loads/{loads[1]['id']}/activate", headers=SOURCES)  # the load with a failed control
    pin = client.post(P + "/pins", json={"title": "Overdue", "kind": "tile",
                                          "element": {"measure": "AR_OVERDUE"},
                                          "alert": {"op": "above", "threshold": 1}})
    assert pin.status_code == 201
    assert client.get(P + "/briefs/today").status_code == 404
    first = client.post(P + "/briefs/daily", json={"regenerate": False})
    duplicate = client.post(P + "/briefs/daily", json={"regenerate": False})
    assert first.json()["job_id"] == duplicate.json()["job_id"]
    model = FakeModels()
    brief = complete(client, first, model)
    assert model.calls == 1  # one explanation
    assert [c["id"] for c in brief["cards"]][:2] == ["CASH_BALANCE", "FREE_CASH"]
    assert [c["id"] for c in brief["charts"]] == [
        "collections_trend", "result_by_business", "overdue_customers",
        "unreconciled_accounts", "exposure_by_project"]
    assert brief["controls"] and all(c["label"] for c in brief["controls"])
    assert [a["title"] for a in brief["attention"]["alerts"]] == ["Overdue"]
    assert brief["attention"]["tasks"] == []
    assert brief["provenance"]["sample"] and brief["narrative"]["paragraphs"]
    evidence = [d["title"] for d in model.payloads[0][1]["evidence"]]
    assert "Failed controls" in evidence and "Alerts that fired" in evidence
    cached = client.post(P + "/briefs/daily", json={"regenerate": False})
    assert cached.status_code == 200 and cached.json()["cached"]
    assert cached.json()["id"] == brief["brief_id"]
    other = client.post(P + "/briefs/daily", json={"regenerate": False},
                        headers={"X-Syncra-Persona": "hospitality_head"})
    assert other.status_code == 202  # the cache is per person


def test_metric_insight_breaks_the_figure_down_by_its_drill_path(client):
    body = {"target_type": "metric", "target_id": "AR_OVERDUE",
            "filters": {"business": "Development"}}
    insight = complete(client, client.post(P + "/insights", json=body))
    card = insight["cards"][0]
    expected, _ = measure_value(publication(), "AR_OVERDUE",
                                page_filters={"business": "Development",
                                              "period": "year_to_date"})
    assert Decimal(card["value"]) == Decimal(str(expected))
    related = insight["evidence"]["related_chart"]
    assert related["x"] == "business" and related["spec"]["measures"] == ["AR_OVERDUE"]
    total = sum(Decimal(r["ar_overdue"]) for r in related["data"]["rows"])
    assert total == Decimal(card["value"])
    assert insight["provenance"]["filters"]["business"] == "Development"
    element = {"measure": "AR_OVERDUE", "filters": {"business": "Development"}}
    narrowed = complete(client, client.post(P + "/insights", json={
        "target_type": "metric", "element": element}))
    assert narrowed["evidence"]["related_chart"]["x"] == "project"


def test_chart_insight_by_standard_id_or_element(client):
    standard = complete(client, client.post(P + "/insights", json={
        "target_type": "chart", "target_id": "overview.result_by_business"}))
    assert standard["charts"][0]["spec"]["id"] == "result_by_business"
    element = {"kind": "bar", "measures": ["AP_OPEN"], "group_by": ["vendor"], "limit": 5}
    drawn = complete(client, client.post(P + "/insights", json={
        "target_type": "chart", "element": element}))
    assert len(drawn["charts"][0]["data"]["rows"]) <= 5


def test_insight_targets_are_checked_and_pinned(client):
    for body, status in [
        ({"target_type": "chart", "target_id": "unknown"}, 404),
        ({"target_type": "metric", "target_id": "NOT_A_KPI"}, 404),
        ({"target_type": "metric"}, 422),
        ({"target_type": "chart", "element": {"kind": "line", "measures": ["AP_OPEN"],
                                              "group_by": ["vendor"]}}, 422),
        ({"target_type": "metric", "target_id": "AR_OPEN", "publication_id": str(uuid4())}, 404),
    ]:
        assert client.post(P + "/insights", json=body).status_code == status, body
    identifier = str(publication()["id"])
    accepted = client.post(P + "/insights", json={"target_type": "metric",
                                                   "target_id": "AR_OPEN",
                                                   "publication_id": identifier})
    assert str(get_job(accepted.json()["job_id"])["publication_id"]) == identifier
