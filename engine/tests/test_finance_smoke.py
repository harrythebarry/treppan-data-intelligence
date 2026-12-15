"""First checks on the finance foundation: loads, controls, access, drill and the task loop."""

from decimal import Decimal

from tests.conftest import as_persona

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
