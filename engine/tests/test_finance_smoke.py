"""First checks on the finance foundation: loads, controls, access, drill and the task loop."""

from decimal import Decimal

from tests.conftest import SOURCES, as_persona

P = "/api/v1"


def test_three_loads_with_planted_control_failure(client):
    loads = client.get(P + "/loads").json()["loads"]
    assert [x["as_of"] for x in loads] == ["2026-10-31", "2026-11-10", "2026-11-17"]
    assert [x["controls_passed"] for x in loads] == [8, 7, 8]
    assert loads[-1]["active"] and loads[-1]["sample"]


def test_persona_sees_only_its_business(client):
    everything = client.get(P + "/filters").json()["businesses"]
    hospitality = client.get(P + "/filters", headers=as_persona("hospitality_head")).json()
    assert len(everything) == 6
    assert hospitality["businesses"] == ["Hospitality"]
    assert hospitality["projects"] == []


def test_drilled_rows_sum_to_the_figure(client):
    body = {"measure": "AR_OVERDUE", "filters": {"project": "Lake Central"}, "limit": 200}
    drilled = client.post(P + "/drill", json=body).json()
    total = sum(Decimal(r["overdue_aed"]) for r in drilled["rows"]["rows"])
    assert drilled["row_total"] == len(drilled["rows"]["rows"])
    assert total == Decimal(drilled["value"])


def test_task_closes_only_when_the_figure_moves(client):
    loads = client.get(P + "/loads").json()["loads"]
    cell = {"project": "Treppan Tower", "month": "2026-10-01"}
    client.post(f"{P}/loads/{loads[0]['publication_id']}/activate", headers=SOURCES)
    created = client.post(P + "/tasks", json={
        "title": "Recover the October milestone invoices", "measure": "COLLECTIONS_VS_PLAN",
        "filters": cell, "target_op": "gte", "target_value": 90,
        "owner_id": "collections_lead", "watchers": ["cfo"]})
    assert created.status_code == 201
    task_id = created.json()["id"]
    assert client.get(f"{P}/tasks/{task_id}").json()["state"] == "open"
    client.post(f"{P}/loads/{loads[1]['publication_id']}/activate", headers=SOURCES)
    client.patch(f"{P}/tasks/{task_id}", json={"work_status": "done"})
    waiting = client.get(f"{P}/tasks/{task_id}").json()
    assert waiting["state"] == "awaiting_figure" and not waiting["target_met"]
    client.post(f"{P}/loads/{loads[2]['publication_id']}/activate", headers=SOURCES)
    closed = client.get(f"{P}/tasks/{task_id}").json()
    assert closed["state"] == "closed" and Decimal(closed["current_value"]) >= 90
