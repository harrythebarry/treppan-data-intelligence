"""Every catalogue KPI equals the independent oracle exactly, on every load and in every cut."""

from decimal import Decimal

import pytest

from app.oracle import MEASURES, NOT_COVERED, RATIOS
from app.semantic_model import run_request
from tests.conftest import FULL_ACCESS, SOURCES, as_persona, scope_for

P = "/api/v1"
PERSONAS = ["ceo", "cfo", "finance_manager", "head_sales", "collections_lead",
            "project_finance_trt", "hospitality_head"]


def number(value):
    return None if value is None else Decimal(str(value))


def measures_with(dimension):
    from app.domain import registry_model

    model = registry_model()
    return [m for m in MEASURES if model.dimension_column(model.measures[m]["view"], dimension)]


def sql(pub, measure, group_by=(), page=None, scope=FULL_ACCESS, **request):
    group_by = list(group_by)
    if MEASURES[measure][1] == "series" and "month" not in group_by:
        group_by.append("month")
    data = run_request(pub, dict(measures=[measure], group_by=group_by, **request), page or {},
                       scope=scope)
    assert not data["truncated"]
    column = measure.lower()
    if not group_by:
        return number(data["rows"][0][column])
    return {tuple(r[d] for d in group_by): number(r[column]) for r in data["rows"]}


def expected(oracle, measure, group_by=(), **kwargs):
    group_by = list(group_by)
    if MEASURES[measure][1] == "series" and "month" not in group_by:
        group_by.append("month")
    value = oracle.value(measure, group_by=group_by or None, **kwargs)
    if isinstance(value, dict):
        return {k: number(v) for k, v in value.items()}
    return number(value)


def differences(pub, oracle, measures, group_by=(), page=None, scope=None, **request):
    found = []
    for measure in measures:
        got = sql(pub, measure, group_by, page, scope_for(scope) if scope else FULL_ACCESS,
                  **request)
        want = expected(oracle, measure, group_by, page=page, scope=scope,
                        **{k: v for k, v in request.items() if k in ("period", "filters")})
        if got != want:
            found.append((measure, got, want))
    return found


def test_every_measure_is_covered_by_the_oracle():
    from app.domain import registry_model

    assert set(MEASURES) == set(registry_model().measures)
    assert not NOT_COVERED
    assert RATIOS <= set(MEASURES)


@pytest.mark.parametrize("index", [0, 1, 2])
def test_every_kpi_equals_the_oracle_on_every_load(loads, oracles, index):
    pub = loads[index]
    oracle = oracles[str(pub["as_of"])]
    assert differences(pub, oracle, MEASURES) == []


@pytest.mark.parametrize("index", [0, 2])
@pytest.mark.parametrize("dimension", ["business", "project", "entity"])
def test_grouped_kpis_equal_the_oracle(loads, oracles, index, dimension):
    pub = loads[index]
    found = differences(pub, oracles[str(pub["as_of"])], measures_with(dimension), [dimension])
    assert found == []


def test_monthly_kpis_for_the_year_to_date_equal_the_oracle(loads, oracles):
    pub = loads[-1]
    found = differences(pub, oracles[str(pub["as_of"])], measures_with("month"), ["month"],
                        period="year_to_date")
    assert found == []


@pytest.mark.parametrize("period", ["this_month", "last_month", "this_quarter", "last_quarter",
                                    "last_12_months", "all"])
def test_flows_follow_the_period_and_balances_stay_at_the_load_date(loads, oracles, period):
    """Cash balances follow a period that ends on an earlier month end (last month, last
    quarter); every other balance stays as of the load date."""
    pub = loads[1]
    assert differences(pub, oracles[str(pub["as_of"])], MEASURES, period=period) == []


@pytest.mark.parametrize("period", ["2025-Q4", "2026-03", "2025"])
@pytest.mark.parametrize("dimension", [None, "business", "project", "bank_account"])
def test_cash_at_a_past_month_end_equals_the_oracle(loads, oracles, period, dimension):
    pub = loads[-1]
    group_by = [dimension] if dimension else []
    cash = ["CASH_BALANCE", "FREE_CASH", "RESTRICTED_CASH"]
    assert differences(pub, oracles[str(pub["as_of"])], cash, group_by, period=period) == []
    data = run_request(pub, {"measures": cash, "group_by": group_by, "period": period},
                       scope=FULL_ACCESS)
    assert data["as_at"] == data["period"]["date_to"] == data["as_of"]


@pytest.mark.parametrize("page", [{"business": "Development"}, {"business": "Hospitality"},
                                  {"project": "TRT"}, {"entity": "FPUK"}])
def test_page_filters_equal_the_oracle(loads, oracles, page):
    pub = loads[-1]
    assert differences(pub, oracles[str(pub["as_of"])], MEASURES, page=page) == []


def test_dimension_filters_with_one_and_several_values(loads, oracles):
    pub = loads[-1]
    oracle = oracles[str(pub["as_of"])]
    for filters in ({"project": "Treppan Tower"}, {"project": ["Lake Central", "Treppan Tower"]},
                    {"ageing_bucket": ["61-90 days", "Over 90 days"]}):
        measures = [m for m in measures_with(next(iter(filters))) if MEASURES[m][1] != "series"]
        assert differences(pub, oracle, measures, filters=filters) == []


@pytest.mark.parametrize("persona", PERSONAS)
def test_a_restricted_persona_equals_the_oracle_restricted_the_same_way(loads, oracles,
                                                                          persona):
    pub = loads[-1]
    oracle = oracles[str(pub["as_of"])]
    scope = oracle.scope_of(persona)
    assert differences(pub, oracle, MEASURES, scope=scope) == []
    assert differences(pub, oracle, measures_with("business"), ["business"], scope=scope) == []


def test_the_http_api_returns_the_oracle_figures_as_strings(client, loads, oracles):
    oracle = oracles[str(loads[-1]["as_of"])]
    for measure in ("AR_OPEN", "COLLECTIONS_VS_PLAN", "NET_RESULT", "UNRECONCILED_LINES"):
        body = {"request": {"measures": [measure], "group_by": ["business"],
                            "period": "year_to_date"}}
        data = client.post(P + "/metrics/query", json=body).json()
        got = {r["business"]: r[measure.lower()] for r in data["rows"]}
        assert all(isinstance(v, (str, int)) for v in got.values())
        want = oracle.value(measure, group_by=["business"], period="year_to_date")
        assert {k: number(v) for k, v in got.items()} == {k[0]: number(v)
                                                           for k, v in want.items()}
    scope = oracle.scope_of("hospitality_head")
    data = client.post(P + "/metrics/query", headers=as_persona("hospitality_head"),
                       json={"request": {"measures": ["CASH_BALANCE"]}}).json()
    assert number(data["rows"][0]["cash_balance"]) == oracle.value("CASH_BALANCE", scope=scope)
    tile = client.post(P + "/elements/render",
                       json={"kind": "tile", "element": {"measure": "AR_OPEN"}}).json()
    assert isinstance(tile["value"], str)
    assert isinstance(tile["compare"]["delta"], str)
    assert number(tile["value"]) == oracle.value("AR_OPEN")


def test_controls_equal_the_oracle_on_every_load(client, loads, oracles):
    for pub in loads:
        client.post(f"{P}/loads/{pub['id']}/activate", headers=SOURCES)
        body = client.get(P + "/controls").json()
        want = oracles[str(pub["as_of"])].controls()
        assert {c["control_id"]: c["status"] for c in body["controls"]} == {
            k: v["status"] for k, v in want.items()}
        for control in body["controls"]:
            assert isinstance(control["actual_aed"], str)
            assert Decimal(control["actual_aed"]) == want[control["control_id"]]["actual"]
            assert Decimal(control["expected_aed"]) == want[control["control_id"]]["expected"]


def test_month_end_cash_carries_months_without_movement(loads, oracles):
    pub = loads[-1]
    oracle = oracles[str(pub["as_of"])]
    data = run_request(pub, {"measures": ["CASH_CLOSING"], "group_by": ["bank_account", "month"],
                             "limit": 1000}, scope=FULL_ACCESS)
    assert not data["truncated"]
    got = {(r["bank_account"], r["month"]): number(r["cash_closing"]) for r in data["rows"]}
    want = oracle.value("CASH_CLOSING", group_by=["bank_account", "month"])
    assert got == {k: Decimal(v) for k, v in want.items()}
    quiet = [r for r in oracle.view("v_cash_monthly") if r["net_movement_aed"] == 0]
    assert quiet, "the sample should have an account month with no bank lines"
    for row in quiet:
        assert got[(row["account_label"], row["month"].isoformat())] == row["closing_balance_aed"]
    months = {}
    for account, month in got:
        months.setdefault(account, []).append(month)
    first, last = "2025-01-01", pub["as_of"].replace(day=1).isoformat()
    for account, seen in months.items():
        assert sorted(seen)[0] == first and sorted(seen)[-1] == last
        assert len(seen) == 23, account  # January 2025 to November 2026, no gaps
