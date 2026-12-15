"""The compiler applies the finance rules of design section 5.2 and binds every user value."""

from datetime import date, timedelta
from decimal import Decimal

import pytest

from app.errors import ServiceError
from app.semantic_model import (
    MetricRequest,
    comparison,
    compile_request,
    measure_value,
    resolve_period,
    run_request,
)
from tests.conftest import FULL_ACCESS

P = "/api/v1"


def number(value):
    return None if value is None else Decimal(str(value))


@pytest.fixture(scope="module")
def model(database):
    from app.domain import registry_model

    return registry_model()


def compiled(model, as_of=date(2026, 11, 17), page=None, **request):
    return compile_request(model, MetricRequest(**request), page or {}, as_of)


def refused(model, **request):
    with pytest.raises(ServiceError) as error:
        compiled(model, **request)
    assert error.value.code == "invalid_request" and error.value.status_code == 422
    return error.value.message


def test_a_month_end_balance_must_be_grouped_by_month_or_name_one_month(model):
    assert "month-end balance" in refused(model, measures=["CASH_CLOSING"])
    assert "month-end balance" in refused(model, measures=["CASH_CLOSING"],
                                          group_by=["business"])
    assert "month-end balance" in refused(model, measures=["CASH_CLOSING"], group_by=["quarter"])
    # Two months in the filter would add two month-ends together.
    assert "month-end balance" in refused(
        model, measures=["CASH_CLOSING"], filters={"month": ["2026-09-01", "2026-10-01"]})
    compiled(model, measures=["CASH_CLOSING"], group_by=["month"])
    compiled(model, measures=["CASH_CLOSING"], filters={"month": "2026-10-01"})
    compiled(model, measures=["CASH_CLOSING"], filters={"month": ["2026-10-01"]})
    compiled(model, measures=["CASH_CLOSING"], group_by=["month"],
             filters={"month": ["2026-09-01", "2026-10-01"]})


def test_unknown_measures_and_dimensions_are_422_invalid_request(client):
    for request in ({"measures": ["NOT_A_KPI"]},
                    {"measures": ["AR_OPEN"], "group_by": ["colour"]},
                    {"measures": ["AR_OPEN"], "filters": {"colour": "red"}},
                    {"measures": ["CASH_CLOSING"]}):
        response = client.post(P + "/metrics/query", json={"request": request})
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "invalid_request"


def test_a_dimension_the_view_lacks_is_refused(model):
    assert "cannot be broken down by project" in refused(
        model, measures=["VAT_BLOCKED"], group_by=["project"])
    assert "cannot be filtered by customer" in refused(
        model, measures=["CASH_BALANCE"], filters={"customer": "Unit buyer"})
    # Each measure keeps its own view in a mixed request.
    assert "cannot be broken down by vendor" in refused(
        model, measures=["AP_OPEN", "AR_OPEN"], group_by=["vendor"])


def test_every_named_dimension_column_carries_the_same_values_in_every_view(model):
    """A dimension with a display column (project -> project_name) must never fall back to a
    column with other values (the project code) in a view that lacks the display column."""
    for name, view in model.views.items():
        for dimension, info in model.dimensions.items():
            if "column" in info and dimension in view["columns"]:
                assert info["column"] in view["columns"], (name, dimension)


def test_a_balance_ignores_the_date_range_and_a_flow_respects_it(loads, oracles):
    pub = loads[-1]
    oracle = oracles[str(pub["as_of"])]
    everything = measure_value(pub, "AR_OPEN", scope=FULL_ACCESS)[0]
    for period in ("this_month", "last_quarter", "year_to_date"):
        assert measure_value(pub, "AR_OPEN", period=period, scope=FULL_ACCESS)[0] == everything
        flow = number(measure_value(pub, "CASH_RECEIPTS", period=period, scope=FULL_ACCESS)[0])
        assert flow == oracle.value("CASH_RECEIPTS", period=period)
    assert number(measure_value(pub, "CASH_RECEIPTS", scope=FULL_ACCESS)[0]) > number(
        measure_value(pub, "CASH_RECEIPTS", period="this_month", scope=FULL_ACCESS)[0])
    start, end = date(2026, 8, 3), date(2026, 9, 12)
    flow = measure_value(pub, "NET_CASH_MOVEMENT", date_from=start, date_to=end,
                         scope=FULL_ACCESS)[0]
    assert number(flow) == oracle.value("NET_CASH_MOVEMENT", date_from=start, date_to=end)


def test_period_presets_resolve_against_the_load_not_today(loads):
    october = loads[0]
    assert october["as_of"] == date(2026, 10, 31) and date.today() > october["as_of"]
    data = run_request(october, {"measures": ["CASH_RECEIPTS"], "period": "this_month"},
                       scope=FULL_ACCESS)
    assert data["period"] == {"preset": "this_month", "label": "This month",
                              "date_from": "2026-10-01", "date_to": "2026-10-31"}
    assert data["as_of"] == "2026-10-31"
    as_of = date(2026, 11, 17)
    assert resolve_period("this_month", as_of) == (date(2026, 11, 1), as_of)
    assert resolve_period("last_month", as_of) == (date(2026, 10, 1), date(2026, 10, 31))
    assert resolve_period("this_quarter", as_of) == (date(2026, 10, 1), as_of)
    assert resolve_period("last_quarter", as_of) == (date(2026, 7, 1), date(2026, 9, 30))
    assert resolve_period("year_to_date", as_of) == (date(2026, 1, 1), as_of)
    assert resolve_period("last_12_months", as_of) == (date(2025, 12, 1), as_of)
    assert resolve_period("next_13_weeks", as_of) == (as_of, as_of + timedelta(days=91))
    assert resolve_period("all", as_of) == (None, None)
    assert resolve_period("last_quarter", date(2026, 2, 3)) == (date(2025, 10, 1),
                                                               date(2025, 12, 31))
    assert resolve_period("last_month", date(2026, 1, 9)) == (date(2025, 12, 1),
                                                             date(2025, 12, 31))
    with pytest.raises(ServiceError):
        resolve_period("next_year", as_of)


def test_a_request_period_beats_its_dates_and_the_page(model):
    sql, (start, end) = compiled(model, measures=["CASH_RECEIPTS"], period="this_month",
                                 date_from=date(2025, 1, 1), page={"period": "all"})
    assert (start, end) == (date(2026, 11, 1), date(2026, 11, 17))
    _, (start, end) = compiled(model, measures=["CASH_RECEIPTS"], page={"period": "last_month"})
    assert (start, end) == (date(2026, 10, 1), date(2026, 10, 31))
    _, (start, end) = compiled(model, measures=["CASH_RECEIPTS"],
                               page={"date_from": "2026-02-01", "date_to": "2026-02-28"})
    assert (start, end) == (date(2026, 2, 1), date(2026, 2, 28))


def test_filters_bind_one_value_and_several(model):
    one = compiled(model, measures=["AR_OPEN"], filters={"project": "Lake Central"})[0][0]
    assert "project_name = :f_project_0" in one["sql"]
    assert one["params"]["f_project_0"] == "Lake Central"
    several = compiled(model, measures=["AR_OPEN"],
                       filters={"project": ["Lake Central", "Treppan Tower"]})[0][0]
    assert "project_name IN (:f_project_0, :f_project_1)" in several["sql"]
    dated = compiled(model, measures=["AR_OPEN"], filters={"month": "2026-10-01"})[0][0]
    assert "CAST(month AS text) = :f_month_0" in dated["sql"]
    assert "A filter needs at least one value." in refused(
        model, measures=["AR_OPEN"], filters={"project": []})


def test_no_user_value_reaches_the_sql_text(model):
    hostile = "x'); DROP TABLE app.tasks; --"
    queries, _ = compiled(model, measures=["AR_OPEN", "CASH_RECEIPTS", "NET_RESULT"],
                          group_by=["business"], filters={"business": [hostile, "a\"b"]},
                          date_from=date(2026, 1, 1), date_to=date(2026, 3, 31), limit=7)
    for query in queries:
        assert hostile not in query["sql"] and "a\"b" not in query["sql"]
        assert "2026-01-01" not in query["sql"] and "2026-03-31" not in query["sql"]
        assert hostile in query["params"].values()
        assert "LIMIT 8" in query["sql"]
    for bad in ({"measures": ["AR_OPEN; DROP TABLE x"]},
                {"measures": ["AR_OPEN"], "group_by": ["business; DROP TABLE x"]},
                {"measures": ["AR_OPEN"], "filters": {"project_name = 'x' OR 1=1 --": "y"}}):
        refused(model, **bad)
    with pytest.raises(ValueError):
        MetricRequest(measures=["AR_OPEN"], sort="value_desc; DROP TABLE x")
    with pytest.raises(ValueError):
        MetricRequest(measures=["AR_OPEN"], limit="5; DROP TABLE x")


def test_requests_across_views_merge_on_dimension_values(loads, oracles):
    pub = loads[-1]
    oracle = oracles[str(pub["as_of"])]
    parts = ["COST_TO_COMPLETE", "ESCROW_BALANCE", "UNCOLLECTED_INSTALMENTS", "CASH_EXPOSURE"]
    data = run_request(pub, {"measures": parts, "group_by": ["project"]}, scope=FULL_ACCESS)
    assert len(data["query_ids"]) == 2
    assert data["columns"] == ["project"] + [m.lower() for m in parts]
    projects = [r["project"] for r in data["rows"]]
    assert len(projects) == len(set(projects)) == len(oracle.t["projects"])
    for row in data["rows"]:
        for measure in parts:
            want = oracle.value(measure, group_by=["project"]).get((row["project"],))
            assert number(row[measure.lower()]) == want, (row["project"], measure)
        if row["cost_to_complete"] is not None:
            assert number(row["cost_to_complete"]) - number(row["escrow_balance"]) - number(
                row["uncollected_instalments"]) == number(row["cash_exposure"])
    weekly = run_request(pub, {"measures": ["SCHEDULED_RECEIPTS", "SCHEDULED_PAYMENTS"],
                               "group_by": ["due_week"], "period": "next_13_weeks"},
                         scope=FULL_ACCESS)
    weeks = [r["due_week"] for r in weekly["rows"]]
    assert weeks == sorted(weeks) and len(weeks) == len(set(weeks))
    for measure in ("SCHEDULED_RECEIPTS", "SCHEDULED_PAYMENTS"):
        want = oracle.value(measure, group_by=["due_week"], period="next_13_weeks")
        got = {(r["due_week"],): number(r[measure.lower()]) for r in weekly["rows"]
               if r[measure.lower()] is not None}
        assert got == want


def test_ordered_dimensions_keep_their_declared_order(loads, model):
    pub = loads[-1]
    buckets = model.dimensions["ageing_bucket"]["order"]
    rows = run_request(pub, {"measures": ["AR_OPEN"], "group_by": ["ageing_bucket"],
                             "sort": "value_desc"}, scope=FULL_ACCESS)["rows"]
    assert [r["ageing_bucket"] for r in rows] == [b for b in buckets
                                                  if b in {r["ageing_bucket"] for r in rows}]
    rows = run_request(pub, {"measures": ["NET_RESULT"], "group_by": ["statement_line"]},
                       scope=FULL_ACCESS)["rows"]
    lines = model.dimensions["statement_line"]["order"]
    listed = [r["statement_line"] for r in rows if r["statement_line"] in lines]
    assert listed == [x for x in lines if x in listed]
    assert [r["statement_line"] for r in rows][:len(listed)] == listed  # unlisted values last
    # As the series of a stacked chart: within each business the buckets keep their order.
    rows = run_request(pub, {"measures": ["AR_OPEN"], "group_by": ["business", "ageing_bucket"]},
                       scope=FULL_ACCESS)["rows"]
    seen = []
    for row in rows:
        if row["business"] not in seen:
            seen.append(row["business"])
        within = [r["ageing_bucket"] for r in rows if r["business"] == row["business"]]
        assert within == sorted(within, key=buckets.index)
    assert [r["business"] for r in rows] == sorted(
        [r["business"] for r in rows], key=seen.index)


def test_time_dimensions_come_in_time_order_unless_a_sort_is_asked_for(loads):
    pub = loads[-1]
    rows = run_request(pub, {"measures": ["SALES_VALUE"], "group_by": ["month"],
                             "period": "last_12_months"}, scope=FULL_ACCESS)["rows"]
    assert [r["month"] for r in rows] == sorted(r["month"] for r in rows)
    # The time dimension second: still time order within each project, not value order.
    rows = run_request(pub, {"measures": ["SALES_VALUE"], "group_by": ["project", "month"],
                             "period": "year_to_date"}, scope=FULL_ACCESS)["rows"]
    assert [(r["project"], r["month"]) for r in rows] == sorted(
        (r["project"], r["month"]) for r in rows)
    rows = run_request(pub, {"measures": ["SALES_VALUE"], "group_by": ["month"],
                             "sort": "value_desc"}, scope=FULL_ACCESS)["rows"]
    values = [number(r["sales_value"]) for r in rows]
    assert values == sorted(values, reverse=True)


def test_a_limit_that_cuts_rows_off_is_reported(loads):
    pub = loads[-1]
    cut = run_request(pub, {"measures": ["AR_OPEN"], "group_by": ["business"], "limit": 2},
                      scope=FULL_ACCESS)
    assert cut["row_count"] == 2 and cut["truncated"]
    whole = run_request(pub, {"measures": ["AR_OPEN"], "group_by": ["business"], "limit": 50},
                        scope=FULL_ACCESS)
    assert whole["row_count"] > 2 and not whole["truncated"]
    customers = run_request(pub, {"measures": ["AR_OPEN"], "group_by": ["customer"]},
                            scope=FULL_ACCESS)
    assert customers["truncated"] == (customers["row_count"] == 500)


def test_comparison_uses_the_prior_period_for_flows_and_the_prior_load_for_balances(
        loads, oracles):
    first, middle, latest = loads
    oracle = oracles[str(latest["as_of"])]
    value, data = measure_value(latest, "CASH_RECEIPTS", period="this_month")
    compare = comparison(latest, "CASH_RECEIPTS", value, data, {}, {})
    # This month so far (1 to 17 November) against the same days of the month before.
    assert compare["kind"] == "prior_period" and compare["label"] == "1–17 Oct 2026"
    before = oracle.value("CASH_RECEIPTS", date_from=date(2026, 10, 1),
                          date_to=date(2026, 10, 17))
    assert number(compare["value"]) == before
    assert Decimal(compare["delta"]) == number(value) - before
    assert isinstance(compare["delta"], str)
    assert compare["favourable"] == (number(value) > before)
    value, data = measure_value(latest, "AR_OVERDUE")
    compare = comparison(latest, "AR_OVERDUE", value, data, {}, {})
    assert compare["kind"] == "prior_load"
    assert number(compare["value"]) == oracles[str(middle["as_of"])].value("AR_OVERDUE")
    delta = Decimal(compare["delta"])
    assert compare["favourable"] == (None if delta == 0 else delta < 0)  # good is "down"
    value, data = measure_value(latest, "AP_DUE_30")  # good is "none"
    assert comparison(latest, "AP_DUE_30", value, data, {}, {})["favourable"] is None
    value, data = measure_value(first, "AR_OPEN")
    assert comparison(first, "AR_OPEN", value, data, {}, {}) is None  # no earlier load
    value, data = measure_value(latest, "COLLECTIONS_VS_PLAN", period="this_quarter")
    compare = comparison(latest, "COLLECTIONS_VS_PLAN", value, data, {}, {})
    assert compare["kind"] == "prior_period" and compare["delta_pct"] is None
