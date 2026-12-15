"""Time slicing, the filters each dashboard offers, and drill-down in place.

Figures are checked against the independent oracle, which reads the CSV files directly.
"""

from datetime import date
from decimal import Decimal

import pytest
from pydantic import ValidationError

from app.analytics import drill_chart, filter_options, render_element, standard_dashboard
from app.contracts import Filters
from app.dashboards import (
    ChartSpec,
    DashboardSpec,
    dashboard_controls,
    drill_spec,
    time_grains,
    validate_spec,
)
from app.errors import ServiceError
from app.semantic_model import (
    MetricRequest,
    compile_request,
    period_label,
    previous_range,
    range_label,
    resolve_period,
    shift_months,
)
from app.tasks_service import freeze_request
from tests.conftest import as_persona

P = "/api/v1"
AS_OF = date(2026, 11, 17)


def number(value):
    return None if value is None else Decimal(str(value))


@pytest.fixture(scope="module")
def model(database):
    from app.domain import registry_model

    return registry_model()


def tiles(view):
    return [t for s in view["sections"] for t in s["tiles"]]


def charts(view):
    return {c["id"]: c for s in view["sections"] for c in s["charts"]}


# ---------------------------------------------------------------- periods


@pytest.mark.parametrize("period,start,end,label", [
    ("2026", date(2026, 1, 1), AS_OF, "2026 to date"),
    ("2025", date(2025, 1, 1), date(2025, 12, 31), "2025"),
    ("2026-Q3", date(2026, 7, 1), date(2026, 9, 30), "Q3 2026"),
    ("2026-Q4", date(2026, 10, 1), AS_OF, "Q4 2026 to date"),
    ("2026-10", date(2026, 10, 1), date(2026, 10, 31), "October 2026"),
    ("2026-11", date(2026, 11, 1), AS_OF, "November 2026 to date"),
    ("2026-12", date(2026, 12, 1), date(2026, 12, 31), "December 2026"),
    ("2024-02", date(2024, 2, 1), date(2024, 2, 29), "February 2024"),
])
def test_a_calendar_period_ends_on_the_load_date_once_it_has_started(period, start, end, label):
    assert resolve_period(period, AS_OF) == (start, end)
    assert period_label(period, AS_OF) == label


@pytest.mark.parametrize("period", ["2026-13", "2026-Q5", "26", "next_year", "2026-1"])
def test_an_unknown_period_is_refused(period):
    with pytest.raises(ServiceError):
        resolve_period(period, AS_OF)


def test_a_month_end_stays_a_month_end_when_shifted():
    assert shift_months(date(2026, 3, 31), -1) == date(2026, 2, 28)
    assert shift_months(date(2026, 9, 30), -3) == date(2026, 6, 30)
    assert shift_months(date(2026, 11, 17), -1) == date(2026, 10, 17)
    assert shift_months(date(2024, 2, 29), -12) == date(2023, 2, 28)


@pytest.mark.parametrize("start,end,step,mode,want", [
    # October against September; the quarter so far against the same weeks of the last one.
    (date(2026, 10, 1), date(2026, 10, 31), 1, None, (date(2026, 9, 1), date(2026, 9, 30))),
    (date(2026, 10, 1), AS_OF, 3, None, (date(2026, 7, 1), date(2026, 8, 17))),
    # The year so far against the same dates last year.
    (date(2026, 1, 1), AS_OF, 12, None, (date(2025, 1, 1), date(2025, 11, 17))),
    (date(2026, 7, 1), date(2026, 9, 30), 3, "previous_year", (date(2025, 7, 1), date(2025, 9, 30))),
    # A custom range against the equal number of days before it.
    (date(2026, 3, 10), date(2026, 3, 19), None, None, (date(2026, 2, 28), date(2026, 3, 9))),
])
def test_the_period_compared_with(start, end, step, mode, want):
    assert previous_range(start, end, step, mode) == want


@pytest.mark.parametrize("start,end,label", [
    (date(2026, 9, 1), date(2026, 9, 30), "Sep 2026"),
    (date(2026, 10, 1), date(2026, 10, 17), "1–17 Oct 2026"),
    (date(2026, 7, 1), date(2026, 9, 30), "Q3 2026"),
    (date(2025, 1, 1), date(2025, 12, 31), "2025"),
    (date(2025, 1, 1), date(2025, 11, 17), "1 Jan – 17 Nov 2025"),
    (date(2025, 12, 1), date(2026, 1, 15), "1 Dec 2025 – 15 Jan 2026"),
])
def test_a_range_reads_as_a_period(start, end, label):
    assert range_label(start, end) == label


def test_the_page_offers_relative_and_calendar_periods(loads):
    options = filter_options(loads[-1])
    values = [p["value"] for p in options["periods"]]
    assert values[:7] == ["this_month", "last_month", "this_quarter", "last_quarter",
                          "year_to_date", "last_12_months", "all"]
    assert {"2026", "2025", "2026-Q4", "2025-Q1", "2026-11", "2025-01"} <= set(values)
    assert values.index("2026") < values.index("2026-Q4") < values.index("2026-11")
    assert "2024" not in values
    assert [c["value"] for c in options["compare"]] == ["previous_period", "previous_year",
                                                        "previous_load"]


# ---------------------------------------------------------------- the filter contract


def test_page_filters_take_calendar_periods_and_dimension_filters():
    page = Filters.model_validate({"period": "2026-Q3", "where.customer_segment": "Investor",
                                   "compare": "previous_year"})
    assert page.model_dump(exclude_none=True) == {
        "period": "2026-Q3", "compare": "previous_year", "where.customer_segment": "Investor"}


@pytest.mark.parametrize("bad", [{"period": "2026-13"}, {"colour": "red"},
                                 {"where.Customer": "x"}, {"compare": "last_decade"},
                                 {"where.vendor": ["v"] * 21}])
def test_page_filters_refuse_what_they_do_not_know(bad):
    with pytest.raises(ValidationError):
        Filters.model_validate(bad)


def test_a_dimension_filter_narrows_only_the_views_that_carry_it(model):
    request = MetricRequest(measures=["AR_OPEN", "COLLECTIONS_PLAN"])
    compiled, _ = compile_request(model, request, {"where.customer_segment": "Unit buyer",
                                                   "where.unit_type": ["Villa", "Apartment"]},
                                  AS_OF)
    by_view = {c["view"]: c for c in compiled}
    receivables = by_view["v_receivables"]
    assert "customer_segment = :w_customer_segment_0" in receivables["sql"]
    assert "unit_type IN (:w_unit_type_0, :w_unit_type_1)" in receivables["sql"]
    collections = by_view["v_collections"]
    assert "customer_segment" not in collections["sql"]
    assert "unit_type IN" in collections["sql"]


def test_a_figure_s_own_filter_wins_over_the_page(model):
    request = MetricRequest(measures=["VAT_BLOCKED"], filters={"return_status": "Blocked"})
    compiled, _ = compile_request(model, request, {"where.return_status": "Filed"}, AS_OF)
    assert ":w_return_status_0" not in compiled[0]["sql"]


@pytest.mark.parametrize("page", [{"where.colour": "Red"}, {"where.month": "2026-10-01"}])
def test_a_dimension_filter_must_be_a_dimension_and_not_time(model, page):
    with pytest.raises(ServiceError):
        compile_request(model, MetricRequest(measures=["AR_OPEN"]), page, AS_OF)


# ---------------------------------------------------------------- what each dashboard offers


def test_each_view_offers_the_filters_that_apply_to_it(loads):
    pub = loads[-1]
    receivables = standard_dashboard(pub, "receivables", compare=False)["controls"]
    fields = {f["id"]: f for f in receivables["filters"]}
    assert list(fields) == ["business", "entity", "project", "unit_type", "customer_segment",
                            "ageing_bucket", "milestone"]
    assert fields["customer_segment"]["key"] == "where.customer_segment"
    assert fields["customer_segment"]["applies_to"] < fields["customer_segment"]["of"]
    assert fields["business"]["scope"] and fields["business"]["applies_to"] == fields["business"]["of"]
    assert receivables["time"]["period"] and receivables["time"]["compare"]
    vat = standard_dashboard(pub, "vat", compare=False)["controls"]
    assert [f["id"] for f in vat["filters"]] == ["business", "entity", "return_status"]
    projects = standard_dashboard(pub, "projects", compare=False)["controls"]
    # Every figure on the projects view is a balance: the period moves nothing.
    assert projects["time"]["period"] is False
    cash = standard_dashboard(pub, "cash_flow", compare=False)["controls"]
    assert cash["time"]["fixed"] == ["next_13_weeks"]
    # Every figure on cash and bank is a balance, but cash has a month-end history.
    bank = standard_dashboard(pub, "cash_and_bank", compare=False)["controls"]
    assert bank["time"]["period"] and bank["time"]["compare"]


def test_cash_follows_a_period_that_ends_on_a_past_month_end(loads, oracles):
    """Q3 shows cash on 30 September, compared with 30 June; receivables, which have no
    month-end history, stay as of the load date and say so."""
    pub = loads[-1]
    oracle = oracles[str(pub["as_of"])]
    view = standard_dashboard(pub, "overview", {"period": "2026-Q3"})
    cash = next(t for t in tiles(view) if t["id"] == "CASH_BALANCE")
    assert cash["as_at"] == cash["as_of"] == "2026-09-30"
    assert number(cash["value"]) == oracle.cash_on(date(2026, 9, 30))
    assert cash["compare"]["kind"] == "prior_period" and cash["compare"]["label"] == "30 Jun 2026"
    assert number(cash["compare"]["value"]) == oracle.cash_on(date(2026, 6, 30))
    assert cash["trend"][-1]["month"] == "2026-09-01"
    assert number(cash["trend"][-1]["value"]) == number(cash["value"])
    free = next(t for t in tiles(view) if t["id"] == "FREE_CASH")
    assert free["as_at"] == "2026-09-30" and free["trend"]
    assert number(free["value"]) == oracle.value("FREE_CASH", period="2026-Q3")
    overdue = next(t for t in tiles(view) if t["id"] == "AR_OVERDUE")
    assert overdue["as_at"] is None and overdue["as_of"] == str(pub["as_of"])
    assert number(overdue["value"]) == oracle.value("AR_OVERDUE")
    chart = next(c for s in view["sections"] for c in s["charts"] if c["id"] == "cash_by_business")
    assert chart["data"]["as_at"] == "2026-09-30"
    got = {r["business"]: number(r["free_cash"]) for r in chart["data"]["rows"]}
    want = oracle.value("FREE_CASH", group_by=["business"], period="2026-Q3")
    assert got == {k[0]: number(v) for k, v in want.items()}
    # The same year a year back, when the page asks for it.
    year = standard_dashboard(pub, "overview", {"period": "2026-Q3", "compare": "previous_year"})
    cash = next(t for t in tiles(year) if t["id"] == "CASH_BALANCE")
    assert cash["compare"]["label"] == "30 Sep 2025"
    # A period that ends on the load date, or mid-month, leaves cash as of the load date.
    for page in ({"period": "this_quarter"}, {"date_from": "2026-09-01", "date_to": "2026-09-15"}):
        cash = next(t for t in tiles(standard_dashboard(pub, "overview", page, compare=False))
                    if t["id"] == "CASH_BALANCE")
        assert cash["as_at"] is None and number(cash["value"]) == oracle.value("CASH_BALANCE")


def test_the_source_of_cash_at_a_month_end_lists_the_month_end_rows(client, loads, oracles):
    pub = loads[-1]
    oracle = oracles[str(pub["as_of"])]
    body = client.post(P + "/drill", json={"measure": "CASH_BALANCE", "breakdown": "business",
                                           "page_filters": {"period": "2026-Q3"}}).json()
    assert body["as_at"] == "2026-09-30"
    assert number(body["value"]) == oracle.cash_on(date(2026, 9, 30))
    rows = body["rows"]["rows"]
    assert {r["month"] for r in rows} == {"2026-09-01"}
    if body["row_total"] == len(rows):
        assert sum(number(r["closing_balance_aed"]) for r in rows) == number(body["value"])
    assert sum(number(r["cash_balance"]) for r in body["breakdown"]["rows"]) == number(
        body["value"])
    assert "month" not in {d["id"] for d in body["dimensions"]}


def test_a_generated_dashboard_is_offered_the_filters_its_figures_carry(model):
    spec = DashboardSpec.model_validate({"title": "Payables", "sections": [{
        "title": "Owed", "tiles": [{"measure": "AP_OPEN"}, {"measure": "AP_OVERDUE"}],
        "charts": [{"kind": "bar", "measures": ["AP_OPEN"], "group_by": ["vendor"]}]}]})
    fields = dashboard_controls(model, spec)["filters"]
    ids = [f["id"] for f in fields]
    assert ids[:3] == ["business", "entity", "project"]
    assert {"vendor_category", "cost_category", "ageing_bucket"} <= set(ids)
    assert len(ids) <= 7 and all(f["applies_to"] == 3 for f in fields)


def test_a_filter_the_model_names_must_be_a_dimension(model):
    spec = DashboardSpec.model_validate({"title": "Payables", "filters": ["vendor", "colour", "month"],
                                         "sections": [{"title": "Owed",
                                                       "tiles": [{"measure": "AP_OPEN"}]}]})
    clean, notes = validate_spec(model, spec)
    assert clean.filters == ["vendor"]
    assert len(notes) == 2


def test_a_filter_the_view_does_not_offer_is_set_aside_and_named(loads, oracles):
    pub = loads[-1]
    oracle = oracles[str(pub["as_of"])]
    view = standard_dashboard(pub, "vat", {"project": "TRT"}, compare=False)
    assert view["ignored_filters"] == [{"key": "project", "label": "Project", "value": "TRT"}]
    assert "project" not in view["filters"]
    tile = next(t for t in tiles(view) if t["id"] == "OUTPUT_VAT")
    assert number(tile["value"]) == Decimal(oracle.value("OUTPUT_VAT", period="year_to_date"))


def test_a_filter_the_view_does_not_list_still_applies_to_the_figures_that_carry_it(
        loads, oracles):
    pub = loads[-1]
    oracle = oracles[str(pub["as_of"])]
    customer = oracle.view("v_receivables")[0]["customer"]
    # Set by "Show only … on this page" after a drill to customers.
    view = standard_dashboard(pub, "receivables", {"where.customer": customer}, compare=False)
    assert view["ignored_filters"] == []
    tile = next(t for t in tiles(view) if t["id"] == "AR_OPEN")
    assert number(tile["value"]) == number(oracle.value("AR_OPEN", filters={"customer": customer}))
    vendor = standard_dashboard(pub, "receivables", {"where.vendor": "x"}, compare=False)
    assert [i["key"] for i in vendor["ignored_filters"]] == ["where.vendor"]


def test_a_dimension_filter_narrows_the_figures_that_carry_it_and_says_which_it_does_not(
        loads, oracles):
    pub = loads[-1]
    oracle = oracles[str(pub["as_of"])]
    segment = oracle.view("v_receivables")[0]["customer_segment"]
    page = {"where.customer_segment": segment}
    view = standard_dashboard(pub, "receivables", page, compare=False)
    for tile in tiles(view):
        measure = tile["request"]["measures"][0]
        if measure.startswith("AR_"):
            want = oracle.value(measure, filters={"customer_segment": segment},
                                period="year_to_date")
            assert number(tile["value"]) == number(want), measure
            assert tile["not_filtered_by"] == []
        if measure.startswith("COLLECTIONS"):
            assert tile["not_filtered_by"] == ["Customer segment"]
            assert number(tile["value"]) == number(oracle.value(measure, period="year_to_date"))


# ---------------------------------------------------------------- the period on every figure


@pytest.mark.parametrize("period", ["2026-Q3", "2026-10", "2025", "2026"])
def test_a_calendar_period_draws_every_figure_over_it(loads, oracles, period):
    pub = loads[-1]
    oracle = oracles[str(pub["as_of"])]
    for template_id in ("cash_flow", "receivables", "profit_and_loss"):
        view = standard_dashboard(pub, template_id, {"period": period}, compare=False)
        assert view["period"]["chosen"] is True
        for tile in tiles(view):
            measure = tile["request"]["measures"][0]
            want = oracle.value(measure, filters=tile["request"]["filters"], period=period)
            assert number(tile["value"]) == number(want), (template_id, measure)
        for chart in charts(view).values():
            if chart["spec"].get("bridge"):
                continue
            # A trend with its own twelve months follows the page; a projection does not.
            want = "next_13_weeks" if chart["id"] in ("projection", "payments_due") else period
            assert chart["period"]["preset"] == want, (template_id, chart["id"])
            request = chart["request"]
            for measure in request["measures"]:
                expected = oracle.value(measure, filters=request["filters"],
                                        group_by=request["group_by"], period=want)
                got = {tuple(r[d] for d in request["group_by"]): number(r[measure.lower()])
                       for r in chart["data"]["rows"] if r[measure.lower()] is not None}
                assert got == {k: Decimal(v) for k, v in expected.items() if k in got}, (
                    template_id, chart["id"], measure)


def test_the_default_period_leaves_each_figure_its_own(loads):
    view = standard_dashboard(loads[-1], "cash_flow", compare=False)
    assert view["period"]["chosen"] is False
    assert charts(view)["monthly_cash"]["period"]["preset"] == "last_12_months"
    assert charts(view)["cash_bridge"]["period"]["preset"] == "year_to_date"


@pytest.mark.parametrize("page,kind,label", [
    ({"period": "2026-10"}, "prior_period", "Sep 2026"),
    ({"period": "2026-10", "compare": "previous_year"}, "prior_year", "Oct 2025"),
    ({"period": "2026-Q3"}, "prior_period", "Q2 2026"),
    ({"period": "year_to_date"}, "prior_period", "1 Jan – 17 Nov 2025"),
])
def test_a_flow_compares_with_the_period_the_page_asks_for(loads, oracles, page, kind, label):
    pub = loads[-1]
    oracle = oracles[str(pub["as_of"])]
    view = standard_dashboard(pub, "cash_flow", page)
    tile = next(t for t in tiles(view) if t["id"] == "CASH_RECEIPTS")
    assert (tile["compare"]["kind"], tile["compare"]["label"]) == (kind, label)
    start, end = previous_range(date.fromisoformat(tile["period"]["date_from"]),
                                date.fromisoformat(tile["period"]["date_to"]),
                                {"2026-10": 1, "2026-Q3": 3, "year_to_date": 12}[page["period"]],
                                page.get("compare"))
    assert number(tile["compare"]["value"]) == number(
        oracle.value("CASH_RECEIPTS", date_from=start, date_to=end))


def test_a_flow_can_compare_with_the_previous_load(loads):
    view = standard_dashboard(loads[-1], "cash_flow", {"period": "2026-10",
                                                       "compare": "previous_load"})
    tile = next(t for t in tiles(view) if t["id"] == "CASH_RECEIPTS")
    assert tile["compare"]["kind"] == "prior_load"


def test_a_tile_carries_the_twelve_months_behind_it_for_a_sparkline(loads, oracles):
    pub = loads[-1]
    oracle = oracles[str(pub["as_of"])]
    view = standard_dashboard(pub, "cash_flow", {"period": "2026-10"})
    receipts = next(t for t in tiles(view) if t["id"] == "CASH_RECEIPTS")
    months = [p["month"] for p in receipts["trend"]]
    assert months[0] == "2025-11-01" and months[-1] == "2026-10-01" and len(months) == 12
    want = oracle.value("CASH_RECEIPTS", group_by=["month"], date_from=date(2025, 11, 1),
                        date_to=date(2026, 10, 31))
    assert {(p["month"],): number(p["value"]) for p in receipts["trend"]} == {
        (str(k[0]),): Decimal(v) for k, v in want.items()}
    assert all(p["complete"] for p in receipts["trend"])
    cash = next(t for t in tiles(view) if t["id"] == "CASH_BALANCE")
    assert cash["trend"][-1]["month"] == "2026-10-01"
    # The year so far ends inside November: its last month is drawn as unfinished.
    ytd = next(t for t in tiles(standard_dashboard(pub, "cash_flow")) if t["id"] == "CASH_RECEIPTS")
    assert ytd["trend"][-1] == dict(ytd["trend"][-1], month="2026-11-01", complete=False)
    overdue = next(t for t in tiles(standard_dashboard(pub, "receivables")) if t["id"] == "AR_OVERDUE")
    assert overdue["trend"] is None


# ---------------------------------------------------------------- drill-down in place


def test_a_chart_drills_down_its_hierarchy_one_level_at_a_time(loads, oracles, model):
    pub = loads[-1]
    oracle = oracles[str(pub["as_of"])]
    view = standard_dashboard(pub, "receivables", compare=False)
    chart = charts(view)["ageing_by_business"]
    assert chart["drill"]["suggested"] == "entity"
    assert chart["drill"]["filter"] == "business"
    first = drill_chart(pub, chart["spec"], "Development", "entity")
    assert first["spec"]["filters"] == {"business": "Development"}
    assert (first["kind"], first["series"], first["x"]) == ("stacked_bar", "ageing_bucket", "entity")
    want = oracle.value("AR_OPEN", filters={"business": "Development"},
                        group_by=["entity", "ageing_bucket"])
    got = {(r["entity"], r["ageing_bucket"]): number(r["ar_open"]) for r in first["data"]["rows"]}
    assert got == {k: Decimal(v) for k, v in want.items()}
    assert first["drill"]["suggested"] == "project"
    entity = first["data"]["rows"][0]["entity"]
    second = drill_chart(pub, first["spec"], entity, "project")
    assert second["spec"]["filters"] == {"business": "Development", "entity": entity}
    assert second["drill"]["suggested"] == "customer"


def test_a_clicked_segment_becomes_a_filter_too(loads, model):
    pub = loads[-1]
    chart = charts(standard_dashboard(pub, "receivables", compare=False))["ageing_by_business"]
    drilled = drill_chart(pub, chart["spec"], "Development", "project", "Over 90 days")
    assert drilled["spec"]["filters"] == {"business": "Development",
                                          "ageing_bucket": "Over 90 days"}
    assert (drilled["kind"], drilled["series"]) == ("bar", None)


@pytest.mark.parametrize("chart_id,value,to,kind", [
    ("cash_bridge", "Customer collections", "business", "bar"),
    ("closing_cash", "2026-10-01", "business", "bar"),
    ("monthly_cash", "2026-10-01", "business", "combo"),
    ("largest_payees", "Employees", "month", "column"),
])
def test_a_drilled_chart_takes_a_form_that_can_show_the_new_cut(model, loads, chart_id, value,
                                                                 to, kind):
    spec = ChartSpec.model_validate(charts(standard_dashboard(
        loads[-1], "cash_flow", compare=False))[chart_id]["spec"])
    drilled = drill_spec(model, spec, value, to)
    assert drilled.kind == kind and drilled.bridge is None
    assert drilled.group_by == [to]
    rendered = render_element(loads[-1], "chart", drilled.model_dump(mode="json",
                                                                      exclude_none=True))
    assert rendered["data"]["rows"]


def test_a_month_end_balance_drills_within_its_month(loads, oracles, model):
    pub = loads[-1]
    oracle = oracles[str(pub["as_of"])]
    spec = charts(standard_dashboard(pub, "cash_flow", compare=False))["closing_cash"]["spec"]
    drilled = drill_chart(pub, spec, "2026-10-01", "business")
    want = oracle.value("CASH_CLOSING", filters={"month": "2026-10-01"}, group_by=["business"])
    got = {(r["business"],): number(r["cash_closing"]) for r in drilled["data"]["rows"]}
    assert got == {k: Decimal(v) for k, v in want.items()}


def test_drilling_refuses_what_the_figure_cannot_be_broken_down_by(model, loads):
    spec = ChartSpec.model_validate(charts(standard_dashboard(
        loads[-1], "vat", compare=False))["net_vat_by_period"]["spec"])
    with pytest.raises(ServiceError):
        drill_spec(model, spec, "2026-Q2", "project")
    with pytest.raises(ServiceError):
        drill_spec(model, spec, "", "entity")


def test_a_trend_switches_between_months_and_quarters(model, loads, oracles):
    pub = loads[-1]
    view = standard_dashboard(pub, "cash_flow", compare=False)
    monthly = charts(view)["monthly_cash"]
    assert [g["id"] for g in monthly["time_grains"]] == ["month", "quarter"]
    # A month-end balance cannot be added across months, so it has no quarter view.
    assert charts(view)["closing_cash"]["time_grains"] == []
    spec = dict(monthly["spec"], group_by=["quarter"])
    quarterly = render_element(pub, "chart", spec)
    oracle = oracles[str(pub["as_of"])]
    want = oracle.value("CASH_RECEIPTS", group_by=["quarter"], period="last_12_months")
    got = {(r["quarter"],): number(r["cash_receipts"]) for r in quarterly["data"]["rows"]}
    assert got == {k: Decimal(v) for k, v in want.items()}
    assert time_grains(model, ChartSpec.model_validate(spec))[0]["id"] == "month"


def test_the_drill_endpoint_draws_the_level_below(client):
    view = client.get(P + "/dashboards/standard/profit_and_loss").json()
    chart = next(c for s in view["sections"] for c in s["charts"] if c["id"] == "result_by_business")
    response = client.post(P + "/charts/drill", json={
        "chart": chart["spec"], "value": "Hospitality", "to": chart["drill"]["suggested"],
        "filters": {"period": "2026-Q4"}})
    assert response.status_code == 200, response.text
    drilled = response.json()["chart"]
    assert drilled["spec"]["filters"] == {"business": "Hospitality"}
    assert drilled["period"]["preset"] == "2026-Q4"
    refused = client.post(P + "/charts/drill", json={"chart": chart["spec"], "value": "x",
                                                     "to": "colour"})
    assert refused.status_code == 422


def test_a_drilled_chart_stays_within_the_person_s_access(client):
    view = client.get(P + "/dashboards/standard/receivables",
                      headers=as_persona("hospitality_head")).json()
    chart = next(c for s in view["sections"] for c in s["charts"] if c["id"] == "ageing_by_business")
    response = client.post(P + "/charts/drill", headers=as_persona("hospitality_head"), json={
        "chart": chart["spec"], "value": "Development", "to": "project"})
    assert response.status_code == 200
    assert response.json()["chart"]["data"]["rows"] == []


# ---------------------------------------------------------------- the cash bridge and tasks


def test_the_bridge_shows_movements_only_under_a_filter_balances_do_not_carry(loads):
    view = standard_dashboard(loads[-1], "cash_flow",
                              {"where.cash_flow_category": "Customer collections"}, compare=False)
    bridge = charts(view)["cash_bridge"]
    assert {r["bridge_role"] for r in bridge["data"]["rows"]} == {"movement"}
    assert "cash flow category" in bridge["note"]
    by_type = standard_dashboard(loads[-1], "cash_flow", {"where.account_type": "Operating"},
                                 compare=False)
    roles = [r["bridge_role"] for r in charts(by_type)["cash_bridge"]["data"]["rows"]]
    assert roles[0] == "opening" and roles[-1] == "closing"


def test_a_task_keeps_the_page_s_dimension_filters(loads):
    frozen = freeze_request(loads[-1], "AR_OVERDUE", {}, {
        "business": "Development", "where.customer_segment": "Unit buyer", "compare": "x",
        "period": "2026-Q3"}, None)
    assert frozen["page_filters"] == {"business": "Development",
                                      "where.customer_segment": "Unit buyer"}
    assert (frozen["date_from"], frozen["date_to"]) == ("2026-07-01", "2026-09-30")


# ---------------------------------------------------------------- filter values


def test_filter_values_come_from_the_views_within_access(client):
    everyone = client.get(P + "/filters/values", params={
        "dimension": ["ageing_bucket", "cost_category"]}).json()["dimensions"]
    assert everyone["ageing_bucket"]["values"][0] == "Not due"
    assert everyone["ageing_bucket"]["values"][-1] == "Over 90 days"
    hospitality = client.get(P + "/filters/values", headers=as_persona("hospitality_head"),
                             params={"dimension": ["vendor"]}).json()["dimensions"]
    allowed = client.get(P + "/filters/values", params={
        "dimension": ["vendor"], "business": "Hospitality"}).json()["dimensions"]
    assert set(hospitality["vendor"]["values"]) == set(allowed["vendor"]["values"])
    assert client.get(P + "/filters/values", params={"dimension": ["month"]}).status_code == 422
