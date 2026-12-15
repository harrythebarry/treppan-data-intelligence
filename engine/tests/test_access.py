"""A persona never receives a row or a filter value outside its businesses and projects, on any
endpoint, and its totals equal the oracle restricted the same way."""

from decimal import Decimal

import pytest

from tests.conftest import as_persona

P = "/api/v1"
PERSONAS = ["ceo", "cfo", "finance_manager", "head_sales", "collections_lead",
            "project_finance_trt", "hospitality_head"]
TEMPLATES = ["overview", "cash_flow", "receivables", "payables", "profit_and_loss",
             "cash_and_bank", "projects", "vat", "close_and_controls"]


def number(value):
    return None if value is None else Decimal(str(value))


@pytest.fixture
def oracle(oracles, loads):
    return oracles[str(loads[-1]["as_of"])]


class Scope:
    def __init__(self, oracle, persona):
        scope = oracle.scope_of(persona)
        self.raw = scope
        self.businesses = scope["businesses"]
        self.codes = scope["projects"]
        self.names = None if self.codes is None else {
            oracle.projects[c]["project_name"] for c in self.codes}
        self.project_business = {p["project_name"]: oracle.entities[p["entity_code"]]["business"]
                                 for p in oracle.projects.values()}

    def check(self, rows, where=""):
        for row in rows:
            if self.businesses is not None and "business" in row:
                assert row["business"] in self.businesses, (where, row)
            for key in ("project", "project_name"):
                if key not in row:
                    continue
                value = row[key]
                if self.names is not None:
                    assert value in self.names or value in self.codes, (where, row)
                if value in self.project_business and self.businesses is not None:
                    assert self.project_business[value] in self.businesses, (where, row)


def test_an_unknown_persona_gets_400(client, anonymous):
    for path in ("/me", "/filters", "/dashboards/standard/overview", "/pins", "/tasks"):
        response = client.get(P + path, headers=as_persona("intruder"))
        assert response.status_code == 400
        assert response.json()["error"]["code"] == "unknown_persona"
    response = client.post(P + "/metrics/query", headers=as_persona("intruder"),
                           json={"request": {"measures": ["AR_OPEN"]}})
    assert response.status_code == 400
    anonymous.cookies.set("syncra_persona", "intruder")
    try:
        assert anonymous.get(P + "/filters").status_code == 400
    finally:
        anonymous.cookies.clear()


@pytest.mark.parametrize("persona", PERSONAS)
def test_filter_values_stay_in_scope(client, oracle, persona):
    scope = Scope(oracle, persona)
    body = client.get(P + "/filters", headers=as_persona(persona)).json()
    me = client.get(P + "/me", headers=as_persona(persona)).json()["person"]
    assert me["id"] == persona
    expected = sorted({e["business"] for e in oracle.entities.values()
                       if scope.businesses is None or e["business"] in scope.businesses})
    assert body["businesses"] == expected
    assert all(e["business"] in expected for e in body["entities"])
    projects = [p["value"] for p in body["projects"]]
    assert all(p["business"] in expected for p in body["projects"])
    if scope.codes is not None:
        assert projects == sorted(scope.codes)
    scope.check([{"business": e["business"]} for e in body["entities"]], "filters")


@pytest.mark.parametrize("persona", PERSONAS)
def test_standard_views_stay_in_scope_and_equal_the_oracle(client, oracle, persona):
    scope = Scope(oracle, persona)
    for template_id in TEMPLATES:
        view = client.get(f"{P}/dashboards/standard/{template_id}",
                          headers=as_persona(persona)).json()
        period = view["filters"]["period"]
        for section in view["sections"]:
            for tile in section["tiles"]:
                want = oracle.value(tile["id"], filters=tile["request"]["filters"],
                                    period=tile["request"]["period"] or period, scope=scope.raw)
                assert number(tile["value"]) == (None if want is None else Decimal(want)), (
                    persona, template_id, tile["id"])
            for chart in section["charts"]:
                scope.check(chart["data"]["rows"], f"{template_id}.{chart['id']}")


@pytest.mark.parametrize("persona", PERSONAS)
def test_queries_drill_and_elements_stay_in_scope(client, oracle, persona):
    scope = Scope(oracle, persona)
    headers = as_persona(persona)
    for measure, group_by in (("AR_OPEN", ["business", "project"]),
                              ("NET_RESULT", ["business", "project"]),
                              ("CASH_BALANCE", ["business", "project"]),
                              ("UNRECONCILED_LINES", ["business", "project"]),
                              ("NET_VAT", ["business"]), ("OPEN_PERIODS", ["business"])):
        data = client.post(P + "/metrics/query", headers=headers,
                           json={"request": {"measures": [measure], "group_by": group_by}}).json()
        scope.check(data["rows"], f"query {measure}")
        want = oracle.value(measure, group_by=group_by, scope=scope.raw)
        got = {tuple(r[d] for d in group_by): number(r[measure.lower()]) for r in data["rows"]}
        assert got == {k: Decimal(v) for k, v in want.items()}, (persona, measure)
        body = {"measure": measure, "breakdown": "business", "limit": 200}
        drilled = client.post(P + "/drill", headers=headers, json=body).json()
        scope.check(drilled["breakdown"]["rows"], f"drill {measure}")
        scope.check(drilled["rows"]["rows"], f"drill rows {measure}")
        assert number(drilled["value"]) == number(oracle.value(measure, scope=scope.raw))
        export = client.post(P + "/drill/export", headers=headers, json=body)
        assert export.status_code == 200
        assert export.text.count("\n") == min(drilled["row_total"], 1000) + 1
    tile = client.post(P + "/elements/render", headers=headers,
                       json={"kind": "tile", "element": {"measure": "AR_OVERDUE"}}).json()
    assert number(tile["value"]) == number(oracle.value("AR_OVERDUE", scope=scope.raw))
    chart = client.post(P + "/elements/render", headers=headers, json={
        "kind": "chart", "element": {"kind": "bar", "measures": ["AP_OPEN"],
                                     "group_by": ["project"]}}).json()
    scope.check(chart["data"]["rows"], "element chart")


@pytest.mark.parametrize("persona", PERSONAS)
def test_pins_and_rooms_render_in_the_persona_scope(client, oracle, persona):
    scope = Scope(oracle, persona)
    headers = as_persona(persona)
    chart = {"kind": "stacked_bar", "measures": ["AR_OPEN"], "group_by": ["project"],
             "series": "ageing_bucket"}
    for kind, element in (("tile", {"measure": "CASH_BALANCE"}), ("chart", chart)):
        created = client.post(P + "/pins", headers=headers,
                              json={"title": "Mine", "kind": kind, "element": element})
        assert created.status_code == 201
    pins = client.get(P + "/pins", headers=headers).json()["pins"]
    assert len(pins) == 2
    tile = next(p for p in pins if p["kind"] == "tile")["rendered"]
    assert number(tile["value"]) == number(oracle.value("CASH_BALANCE", scope=scope.raw))
    scope.check(next(p for p in pins if p["kind"] == "chart")["rendered"]["data"]["rows"], "pin")
    room = client.post(P + "/rooms", headers=headers,
                       json={"title": "Ageing", "kind": "chart", "element": chart}).json()
    rendered = client.get(f"{P}/rooms/{room['id']}", headers=headers).json()["rendered"]
    scope.check(rendered["data"]["rows"], "room")
    want = oracle.value("AR_OPEN", group_by=["project", "ageing_bucket"], scope=scope.raw)
    got = {(r["project"], r["ageing_bucket"]): number(r["ar_open"])
           for r in rendered["data"]["rows"]}
    assert got == {k: Decimal(v) for k, v in want.items()}


def test_the_treppan_tower_lead_sees_no_row_without_a_project_and_no_other_project(
        client, oracle):
    headers = as_persona("project_finance_trt")
    catalog = client.get(P + "/catalog", headers=headers).json()
    for measure in catalog["measures"]:
        dimensions = {d["id"] for d in measure["dimensions"]}
        request = {"measures": [measure["id"]],
                   "group_by": ["project"] if "project" in dimensions else []}
        if measure["kind"] == "series":
            request["group_by"].append("month")
        data = client.post(P + "/metrics/query", headers=headers,
                           json={"request": request}).json()
        if "project" in dimensions:
            assert {r["project"] for r in data["rows"]} <= {"Treppan Tower"}, measure["id"]
        else:
            # Entity-level rows (VAT returns, period close) belong to no project.
            value = data["rows"][0][measure["id"].lower()] if data["rows"] else None
            assert value in (None, 0, "0"), measure["id"]
    drilled = client.post(P + "/drill", headers=headers,
                          json={"measure": "NET_RESULT", "limit": 200}).json()
    assert drilled["row_total"] > 0
    assert {r["project_name"] for r in drilled["rows"]["rows"]} == {"Treppan Tower"}
    filters = client.get(P + "/filters", headers=headers).json()
    assert [p["value"] for p in filters["projects"]] == ["TRT"]
    # Asking for another project explicitly returns nothing.
    data = client.post(P + "/metrics/query", headers=headers, json={
        "request": {"measures": ["AR_OPEN"], "filters": {"project": "Lake Central"}},
        "filters": {"project": "LKC"}}).json()
    assert data["rows"][0]["ar_open"] is None
