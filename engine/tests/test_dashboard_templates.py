"""The nine standard views render on every load and period, and every figure on them is right."""

from datetime import date, timedelta
from decimal import Decimal

import pytest

from app.analytics import PAGE_PERIODS, standard_dashboard
from app.dashboards import DashboardSpec, render, validate_spec
from app.errors import ServiceError
from app.semantic_model import measure_value
from tests.conftest import as_persona

P = "/api/v1"
TEMPLATES = ["overview", "cash_flow", "receivables", "payables", "profit_and_loss",
             "cash_and_bank", "projects", "vat", "close_and_controls"]


def number(value):
    return None if value is None else Decimal(str(value))


@pytest.fixture(scope="module")
def model(database):
    from app.domain import registry_model

    return registry_model()


def tiles(view):
    return [t for s in view["sections"] for t in s["tiles"]]


def charts(view):
    return [c for s in view["sections"] for c in s["charts"]]


def check_figures(pub, oracle, view, page, scope=None):
    period = view["filters"].get("period")
    for tile in tiles(view):
        request = tile["request"]
        again, _ = measure_value(pub, request["measures"][0], request["filters"],
                                 view["filters"], request["period"])
        assert tile["value"] == again, tile["id"]
        want = oracle.value(tile["id"], filters=request["filters"],
                            period=request["period"] or period, scope=scope, page=page)
        assert number(tile["value"]) == (None if want is None else Decimal(want)), (
            view["id"], tile["id"], page)
    for chart in charts(view):
        if chart["spec"].get("bridge"):
            continue
        request = chart["request"]
        rows = chart["data"]["rows"]
        for measure in request["measures"]:
            want = oracle.value(measure, filters=request["filters"],
                                group_by=request["group_by"],
                                period=request["period"] or period, scope=scope, page=page)
            got = {tuple(r[d] for d in request["group_by"]): number(r[measure.lower()])
                   for r in rows if r[measure.lower()] is not None}
            assert got == {k: Decimal(v) for k, v in want.items() if k in got}, (
                view["id"], chart["id"], measure)
            if not chart["data"]["truncated"]:
                assert set(got) == set(want), (view["id"], chart["id"], measure)


def test_the_nine_templates_are_published(client):
    listed = client.get(P + "/dashboards/templates").json()["templates"]
    assert [t["id"] for t in listed] == TEMPLATES


@pytest.mark.parametrize("index", [0, 1, 2])
def test_every_template_renders_on_every_load_with_the_right_figures(loads, oracles, index):
    pub = loads[index]
    for template_id in TEMPLATES:
        view = standard_dashboard(pub, template_id)
        assert view["provenance"]["as_of"] == str(pub["as_of"])
        check_figures(pub, oracles[str(pub["as_of"])], view, {})


@pytest.mark.parametrize("period", PAGE_PERIODS)
def test_every_template_renders_for_every_period(loads, oracles, period):
    pub = loads[-1]
    for template_id in TEMPLATES:
        view = standard_dashboard(pub, template_id, {"period": period}, compare=False)
        assert view["period"]["preset"] == period
        check_figures(pub, oracles[str(pub["as_of"])], view, {"period": period})


@pytest.mark.parametrize("page", [{"business": "Development"}, {"business": "Hospitality"},
                                  {"project": "TRT"}])
def test_every_template_renders_for_a_filtered_page(loads, oracles, page):
    pub = loads[-1]
    for template_id in TEMPLATES:
        view = standard_dashboard(pub, template_id, page, compare=False)
        check_figures(pub, oracles[str(pub["as_of"])], view, page)


@pytest.mark.parametrize("persona", ["hospitality_head", "project_finance_trt", "head_sales"])
def test_every_template_renders_for_a_restricted_persona(client, loads, oracles, persona):
    oracle = oracles[str(loads[-1]["as_of"])]
    scope = oracle.scope_of(persona)
    for template_id in TEMPLATES:
        response = client.get(f"{P}/dashboards/standard/{template_id}",
                              headers=as_persona(persona))
        assert response.status_code == 200, (template_id, response.text)
        view = response.json()
        for tile in tiles(view):
            want = oracle.value(tile["id"], filters=tile["request"]["filters"],
                                period=tile["request"]["period"] or view["filters"]["period"],
                                scope=scope)
            assert number(tile["value"]) == (None if want is None else Decimal(want)), (
                template_id, tile["id"])
            if tile["compare"]:
                assert isinstance(tile["compare"]["delta"], str)


def bridge(view):
    chart = next(c for c in charts(view) if c["id"] == "cash_bridge")
    rows = chart["data"]["rows"]
    name = "net_cash_movement"
    assert [r["bridge_role"] for r in rows][0] == "opening"
    assert [r["bridge_role"] for r in rows][-1] == "closing"
    assert all(isinstance(r[name], str) for r in rows)
    opening, closing = Decimal(rows[0][name]), Decimal(rows[-1][name])
    moves = sum(Decimal(r[name]) for r in rows if r["bridge_role"] == "movement")
    return opening, moves, closing, chart


@pytest.mark.parametrize("period", ["year_to_date", "this_month", "last_month", "last_quarter",
                                    "last_12_months", "all"])
@pytest.mark.parametrize("page", [{}, {"business": "Hospitality"}, {"entity": "FPUK"}])
def test_the_cash_waterfall_runs_from_opening_to_closing_cash(loads, oracles, period, page):
    pub = loads[-1]
    oracle = oracles[str(pub["as_of"])]
    view = standard_dashboard(pub, "cash_flow", dict(page, period=period), compare=False)
    opening, moves, closing, chart = bridge(view)
    assert opening + moves == closing
    start, end = view["period"]["date_from"], view["period"]["date_to"]
    end = pub["as_of"] if end is None else min(pub["as_of"], date.fromisoformat(end))
    assert closing == oracle.cash_on(end, page=page)
    if start:
        day_before = date.fromisoformat(start) - timedelta(days=1)
        assert opening == oracle.cash_on(day_before, page=page)
    else:
        assert opening == oracle.cash_on(date(2000, 1, 1), page=page)
    balance = next(t for t in tiles(view) if t["id"] == "CASH_BALANCE")
    if end == pub["as_of"] or balance["as_at"]:
        # The cash tile is the bridge's closing cash, on the load date or at a month end.
        assert closing == Decimal(balance["value"])
    assert not chart["data"]["truncated"]


def test_validate_spec_drops_what_cannot_be_drawn_and_says_why(model):
    spec = DashboardSpec.model_validate({"title": "Mixed", "sections": [
        {"title": "Figures", "tiles": [{"measure": "AR_OPEN"}, {"measure": "NOT_A_KPI"},
                                       {"measure": "CASH_CLOSING"}],
         "charts": [
             {"kind": "bar", "measures": ["AR_OPEN"], "group_by": ["project"]},
             {"kind": "bar", "measures": ["VAT_BLOCKED"], "group_by": ["project"]},
             {"kind": "line", "measures": ["AR_OPEN"], "group_by": ["project"]},
             {"kind": "pie", "measures": ["AR_OPEN", "AP_OPEN"], "group_by": ["business"]},
             {"kind": "bar", "measures": ["AR_OPEN", "DSO"], "group_by": ["business"]},
             {"kind": "bar", "measures": ["CASH_CLOSING"], "group_by": ["business"]},
             {"kind": "bar", "measures": ["AR_OPEN"], "group_by": ["business"],
              "period": "next_decade"}]}]})
    clean, notes = validate_spec(model, spec)
    assert [t.measure for t in clean.sections[0].tiles] == ["AR_OPEN"]
    assert len(clean.sections[0].charts) == 1
    assert len(notes) == 8
    assert any("NOT_A_KPI is not in the KPI catalogue" in n for n in notes)
    assert any("cannot be broken down by project" in n for n in notes)
    assert any("time dimension" in n for n in notes)
    assert any("part-to-whole" in n for n in notes)
    assert any("different units" in n for n in notes)
    assert any("month-end balance" in n for n in notes)
    assert any("Unknown period" in n for n in notes)
    empty = DashboardSpec.model_validate({"title": "Nothing", "sections": [
        {"title": "x", "tiles": [{"measure": "NOT_A_KPI"}],
         "charts": [{"kind": "line", "measures": ["AR_OPEN"], "group_by": ["business"]}]}]})
    with pytest.raises(ServiceError) as error:
        validate_spec(model, empty)
    assert error.value.code == "empty_dashboard" and error.value.status_code == 422


def test_a_rendered_template_returns_figures_as_strings_and_names_its_period(client):
    view = client.get(P + "/dashboards/standard/receivables",
                      params={"period": "last_quarter"}).json()
    assert view["period"] == {"preset": "last_quarter", "label": "Last quarter",
                              "date_from": "2026-07-01", "date_to": "2026-09-30",
                              "chosen": True}
    assert all(isinstance(t["value"], str) for t in tiles(view) if t["value"] is not None)
    for chart in charts(view):
        for row in chart["data"]["rows"]:
            for column in chart["y"]:
                assert row[column] is None or isinstance(row[column], (str, int))
    unknown = client.get(P + "/dashboards/standard/not_a_view")
    assert unknown.status_code == 404


def test_a_specification_renders_on_the_load_it_is_given(loads, oracles):
    spec = DashboardSpec.model_validate({"title": "One", "default_period": "this_month",
                                         "sections": [{"title": "x", "tiles": [
                                             {"measure": "CASH_RECEIPTS"}]}]})
    for pub in loads:
        view = render(pub, spec, compare=False)
        oracle = oracles[str(pub["as_of"])]
        assert number(tiles(view)[0]["value"]) == oracle.value("CASH_RECEIPTS",
                                                               period="this_month")


def test_the_cash_waterfall_shows_movements_only_under_a_project_scope(client, loads):
    """A project's cash moves through group accounts too, so no opening or closing is drawn."""
    from app.dashboards import PROJECT_BRIDGE_NOTE

    pub = loads[-1]
    for filters, headers in [({"project": "TRT"}, {}), ({}, as_persona("project_finance_trt"))]:
        query = "&".join(f"{k}={v}" for k, v in dict(filters, period="year_to_date").items())
        view = client.get(f"/api/v1/dashboards/standard/cash_flow?{query}", headers=headers).json()
        chart = next(c for s in view["sections"] for c in s["charts"] if c["id"] == "cash_bridge")
        roles = {r["bridge_role"] for r in chart["data"]["rows"]}
        assert roles == {"movement"} and chart["note"] == PROJECT_BRIDGE_NOTE
        total = sum(Decimal(r["net_cash_movement"]) for r in chart["data"]["rows"])
        expected = measure_value(pub, "NET_CASH_MOVEMENT", {}, dict(filters, period="year_to_date"),
                                 scope=None if not headers else
                                 {"allowed_businesses": "Development", "allowed_projects": "TRT"})[0]
        assert total == Decimal(str(expected))
