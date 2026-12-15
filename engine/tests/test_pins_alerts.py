"""My dashboard: pins reload on the current load, threshold alerts, and privacy."""

from decimal import Decimal
from functools import lru_cache

import pytest

from app.oracle import FinanceOracle
from tests.conftest import SOURCES, as_persona

P = "/api/v1"
TILE = {"measure": "AR_OPEN"}
CHART = {"kind": "bar", "measures": ["AR_OPEN"], "group_by": ["business"]}


@lru_cache(maxsize=8)
def oracle_at(folder):
    return FinanceOracle(folder)


def oracle(database, as_of):
    return oracle_at(str(database["input_dir"] / f"load_{as_of}"))


def loads_of(client):
    return client.get(P + "/loads").json()["loads"]


def activate(client, load):
    assert client.post(f"{P}/loads/{load['publication_id']}/activate", headers=SOURCES).status_code == 200


def pin(client, headers=None, **body):
    body = {"title": "Receivables", "kind": "tile", "element": TILE, **body}
    response = client.post(P + "/pins", json=body, headers=headers or {})
    assert response.status_code == 201, response.text
    return response.json()["id"]


def pins(client, headers=None):
    return {p["id"]: p for p in client.get(P + "/pins", headers=headers or {}).json()["pins"]}


def test_a_pin_reloads_with_the_new_value_after_a_later_load(client, database):
    loads = loads_of(client)
    activate(client, loads[0])
    tile_id = pin(client)
    chart_id = pin(client, title="By business", kind="chart", element=CHART)
    filtered_id = pin(client, title="Development", filters={"business": "Development"})
    seen = []
    for load in (loads[0], loads[2]):
        activate(client, load)
        expected = oracle(database, load["as_of"])
        current = pins(client)
        tile = current[tile_id]["rendered"]
        assert isinstance(tile["value"], str) and tile["as_of"] == load["as_of"]
        assert Decimal(tile["value"]) == expected.value("AR_OPEN")
        filtered = current[filtered_id]["rendered"]
        assert Decimal(filtered["value"]) == expected.value(
            "AR_OPEN", page={"business": "Development"})
        rows = current[chart_id]["rendered"]["data"]["rows"]
        assert {r["business"]: Decimal(r["ar_open"]) for r in rows} == {
            k[0]: v for k, v in expected.value("AR_OPEN", group_by=["business"]).items()}
        seen.append(tile["value"])
    assert seen[0] != seen[1]


def test_a_restricted_persona_pins_its_own_figure(client, database):
    hospitality = as_persona("hospitality_head")
    pin_id = pin(client, hospitality)
    latest = oracle(database, loads_of(client)[-1]["as_of"])
    value = pins(client, hospitality)[pin_id]["rendered"]["value"]
    assert Decimal(value) == latest.value(
        "AR_OPEN", scope={"businesses": ["Hospitality"], "projects": None})


@pytest.mark.parametrize("op,offset,fires", [
    ("above", -1, True), ("above", 1, False), ("below", 1, True), ("below", -1, False)])
def test_threshold_alerts(client, database, op, offset, fires):
    value = oracle(database, loads_of(client)[-1]["as_of"]).value("AR_OVERDUE")
    threshold = float(value + offset)
    pin_id = pin(client, title="Overdue", element={"measure": "AR_OVERDUE"},
                 alert={"op": op, "threshold": threshold})
    state = pins(client)[pin_id]["alert_state"]
    assert state["triggered"] is fires and state["op"] == op
    assert Decimal(state["value"]) == value
    fired = client.get(P + "/alerts").json()["alerts"]
    assert [a["pin_id"] for a in fired] == ([pin_id] if fires else [])


def test_change_alert_compares_with_the_previous_load(client, database):
    loads = loads_of(client)
    before = oracle(database, loads[1]["as_of"]).value("AR_OPEN")
    now = oracle(database, loads[2]["as_of"]).value("AR_OPEN")
    change = (now - before) / abs(before) * 100
    fires = pin(client, alert={"op": "change_pct", "threshold": float(abs(change)) - 0.5})
    quiet = pin(client, title="Quiet", alert={"op": "change_pct",
                                              "threshold": float(abs(change)) + 0.5})
    current = pins(client)
    state = current[fires]["alert_state"]
    assert state["triggered"] and Decimal(state["previous"]) == before
    assert state["change_pct"] == float(round(change, 1))
    assert current[quiet]["alert_state"]["triggered"] is False
    assert [a["pin_id"] for a in client.get(P + "/alerts").json()["alerts"]] == [fires]
    activate(client, loads[0])
    first = pins(client)[fires]["alert_state"]
    assert first["triggered"] is False and "No earlier load" in first["message"]


def test_an_alert_on_a_chart_pin_is_refused(client):
    """Regression: creating a chart pin with an alert was accepted."""
    refused = client.post(P + "/pins", json={
        "title": "Chart", "kind": "chart", "element": CHART,
        "alert": {"op": "above", "threshold": 1}})
    assert refused.status_code == 422
    chart_id = pin(client, title="Chart", kind="chart", element=CHART)
    patched = client.patch(f"{P}/pins/{chart_id}", json={"alert": {"op": "above", "threshold": 1}})
    assert patched.status_code == 422
    tile_id = pin(client)
    assert client.patch(f"{P}/pins/{tile_id}", json={
        "alert": {"op": "below", "threshold": 1}}).status_code == 200
    assert pins(client)[tile_id]["alert"] == {"op": "below", "threshold": 1}
    assert client.patch(f"{P}/pins/{tile_id}", json={"clear_alert": True}).status_code == 200
    assert pins(client)[tile_id]["alert"] is None


def test_pins_are_private_to_their_owner(client):
    pin_id = pin(client, alert={"op": "above", "threshold": 0})
    other = as_persona("ceo")
    assert pins(client, other) == {}
    assert client.get(P + "/alerts", headers=other).json()["alerts"] == []
    assert client.patch(f"{P}/pins/{pin_id}", json={"title": "Mine now"},
                        headers=other).status_code == 404
    client.delete(f"{P}/pins/{pin_id}", headers=other)
    assert pins(client)[pin_id]["title"] == "Receivables"
    assert client.delete(f"{P}/pins/{pin_id}").status_code == 204
    assert pins(client) == {}


def test_a_pin_moved_to_another_page_goes_to_its_end(client):
    """Regression: a moved pin kept its old position and landed mid-page."""
    first, second, third = (pin(client, title=f"Home {i}") for i in range(3))
    board = [pin(client, title=f"Board {i}", page="Board pack") for i in range(2)]
    assert [pins(client)[b]["position"] for b in board] == [0, 1]
    assert client.patch(f"{P}/pins/{second}", json={"page": "Board pack"}).status_code == 200
    moved = pins(client)[second]
    assert moved["page"] == "Board pack" and moved["position"] == 2
    # Staying on the same page keeps the place; an explicit position is kept as given.
    assert client.patch(f"{P}/pins/{first}", json={"title": "Renamed",
                                                    "page": "My dashboard"}).status_code == 200
    assert pins(client)[first]["position"] == 0
    assert client.patch(f"{P}/pins/{third}", json={"page": "Board pack",
                                                   "position": 0}).status_code == 200
    assert pins(client)[third]["position"] == 0
    # A new page starts at the beginning.
    assert client.patch(f"{P}/pins/{first}", json={"page": "Fresh"}).status_code == 200
    assert pins(client)[first]["position"] == 0


def test_an_unknown_figure_cannot_be_pinned(client):
    refused = client.post(P + "/pins", json={"title": "x", "kind": "tile",
                                             "element": {"measure": "NOT_A_KPI"}})
    assert refused.status_code == 422
