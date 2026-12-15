"""The planted cases in the sample ledger hold at test scale (database and API) and at full
scale (generator and oracle only, no database)."""

from datetime import date
from decimal import Decimal

import pytest

from app.oracle import FinanceOracle
from app.reconcile import PAYABLES, RECEIVABLES
from app.semantic_model import clear_review_cache, measure_states, measure_value
from tests.conftest import FULL_ACCESS, SOURCES

P = "/api/v1"
OCTOBER_TRT = {"project": "Treppan Tower", "month": "2026-10-01"}
HOSPITALITY_BANK = "OP-FHO-01"


def number(value):
    return None if value is None else Decimal(str(value))


# -- facts stated once, checked on the oracle at both scales ---------------------------------

def october_collections(oracles):
    return [oracles[k].value("COLLECTIONS_VS_PLAN", filters=OCTOBER_TRT) for k in sorted(oracles)]


def losing_businesses(oracle):
    result = oracle.value("NET_RESULT", group_by=["business"], filters={"quarter": "2026-Q4"})
    return sorted(k[0] for k, v in result.items() if v < 0)


def hospitality_account(oracle):
    return next(r for r in oracle.view("v_bank_position") if r["bank_account"] == HOSPITALITY_BANK)


def blocked_returns(oracle):
    return [r for r in oracle.view("v_vat") if r["return_status"] == "Blocked"]


def columns(oracle, name):
    return list(oracle.t[name][0])


def check_planted_facts(oracles):
    first, middle, latest = (oracles[k] for k in sorted(oracles))
    ratios = october_collections(oracles)
    assert ratios[0] < ratios[1] < ratios[2], ratios
    assert ratios[0] < 90 and ratios[1] < 90 <= ratios[2], ratios
    assert losing_businesses(latest) == ["Hospitality"]
    account = hospitality_account(latest)
    assert account["days_since_reconciled"] > 21
    assert account["statement_less_ledger_aed"] == account["unmatched_aed"] != 0
    assert [r for r in blocked_returns(latest) if r["blocked_reason"] and r["blocked_aed"] > 0]
    assert latest.value("VAT_BLOCKED") > 0
    statuses = [{k: v["status"] for k, v in o.controls().items()} for o in (first, middle, latest)]
    assert [s["payables_to_ledger"] for s in statuses] == ["pass", "fail", "pass"]
    assert all(v == "pass" for s in statuses for k, v in s.items() if k != "payables_to_ledger")
    new_columns = [set(columns(b, "ap_invoices")) - set(columns(a, "ap_invoices"))
                   for a, b in ((first, middle), (middle, latest))]
    assert new_columns == [set(), {"retention_pct"}]
    seen = [{r["status"] for r in o.t["ar_invoices"]} for o in (first, middle, latest)]
    assert seen[1] - seen[0] == set() and seen[2] - seen[1] == {"Disputed"}


# -- test scale: database, compiler and API -------------------------------------------------

def test_the_planted_facts_hold_in_the_test_sample(oracles):
    check_planted_facts(oracles)


def test_treppan_tower_october_collections_cross_90_percent_on_the_third_load(loads, oracles):
    values = [number(measure_value(pub, "COLLECTIONS_VS_PLAN", OCTOBER_TRT,
                                   scope=FULL_ACCESS)[0]) for pub in loads]
    assert values == october_collections(oracles)
    assert values[0] < values[1] < values[2] and values[1] < 90 <= values[2]


def test_only_hospitality_loses_money_in_the_fourth_quarter(client, oracles, loads):
    data = client.post(P + "/metrics/query", json={"request": {
        "measures": ["NET_RESULT"], "group_by": ["business"], "period": "this_quarter",
        "sort": "value_asc"}}).json()
    losing = [r["business"] for r in data["rows"] if Decimal(r["net_result"]) < 0]
    assert losing == ["Hospitality"] == losing_businesses(oracles[str(loads[-1]["as_of"])])
    assert data["period"] == {"preset": "this_quarter", "label": "This quarter",
                              "date_from": "2026-10-01", "date_to": "2026-11-17"}


def test_the_hospitality_bank_account_is_unreconciled_for_over_three_weeks(loads, oracles):
    from app.db import all_rows, analytics_connection

    pub = loads[-1]
    with analytics_connection(pub, scope=FULL_ACCESS) as conn:
        row = all_rows("""SELECT days_since_reconciled, statement_less_ledger_aed, unmatched_aed,
                                 unreconciled_lines
                          FROM analytics.v_bank_position WHERE bank_account = :b""",
                       {"b": HOSPITALITY_BANK}, conn)[0]
        lines = all_rows("""SELECT COALESCE(SUM(amount_aed), 0) AS total, COUNT(*) AS n
                            FROM analytics.v_bank_unreconciled
                            WHERE bank_account = :b AND reconciliation_state = 'No ledger document'""",
                         {"b": HOSPITALITY_BANK}, conn)[0]
    assert row["days_since_reconciled"] > 21
    assert row["statement_less_ledger_aed"] == row["unmatched_aed"] == lines["total"] != 0
    expected = hospitality_account(oracles[str(pub["as_of"])])
    assert row["days_since_reconciled"] == expected["days_since_reconciled"]
    assert row["statement_less_ledger_aed"] == expected["statement_less_ledger_aed"]
    lines_by_account = measure_value(pub, "UNRECONCILED_LINES",
                                     {"bank_account": "Hospitality operating"},
                                     scope=FULL_ACCESS)[0]
    assert lines_by_account == row["unreconciled_lines"] > 0


def test_a_blocked_vat_refund_has_its_reason(client):
    drilled = client.post(P + "/drill", json={"measure": "VAT_BLOCKED", "limit": 50}).json()
    assert Decimal(drilled["value"]) > 0
    rows = drilled["rows"]["rows"]
    assert rows and all(r["return_status"] == "Blocked" and r["blocked_reason"] for r in rows)
    vat = client.get(P + "/dashboards/standard/vat").json()
    blocked = next(c for s in vat["sections"] for c in s["charts"] if c["id"] == "blocked_returns")
    assert blocked["data"]["rows"] and all(r["blocked_reason"] for r in blocked["data"]["rows"])


def test_the_payables_control_fails_on_the_middle_load_only(client, loads):
    under_review = []
    for pub in loads:
        client.post(f"{P}/loads/{pub['id']}/activate", headers=SOURCES)
        controls = client.get(P + "/controls").json()["controls"]
        failed = {c["control_id"] for c in controls if c["status"] == "fail"}
        states = measure_states(pub)
        from_controls = {m for m, s in states.items()
                         if any(r.startswith("Control failed") for r in s["reasons"])}
        under_review.append((failed, from_controls))
        tile = client.post(P + "/elements/render",
                           json={"kind": "tile", "element": {"measure": "AP_OPEN"}}).json()
        assert (tile["signoff"]["state"] == "under_review") == (pub["id"] == loads[1]["id"])
    assert under_review == [(set(), set()), ({"payables_to_ledger"}, set(PAYABLES)),
                            (set(), set())]


def test_watch_flags_the_third_load_and_receivables_stay_under_review_until_explained(
        client, loads):
    from app.db import all_rows

    items = {pub["as_of"]: all_rows(
        "SELECT id, kind, subject, detail, measures FROM ops.watch_items WHERE batch_id=:b",
        {"b": pub["batch_id"]}) for pub in loads}
    news = {k: sorted((i["kind"], i["subject"]) for i in v if i["kind"].startswith("new_"))
            for k, v in items.items()}
    first, middle, latest = (pub["as_of"] for pub in loads)
    assert news[first] == [] and news[middle] == []
    assert news[latest] == [("new_column", "ap_invoices.retention_pct"),
                            ("new_value", "ar_invoices.status")]
    status_item = next(i for i in items[latest] if i["subject"] == "ar_invoices.status")
    assert "Disputed" in status_item["detail"]
    watch = client.get(P + "/watch").json()
    assert watch["open"] == len(items[latest])
    receivables = [m for m in RECEIVABLES if m in status_item["measures"]]
    assert receivables
    for measure in receivables:
        tile = client.post(P + "/elements/render",
                           json={"kind": "tile", "element": {"measure": measure}}).json()
        assert tile["signoff"]["state"] == "under_review"
        assert any(r.startswith("Watch:") for r in tile["signoff"]["reasons"])
    for item in items[latest]:
        assert client.post(f"{P}/watch/{item['id']}/explain").status_code == 200
    for measure in receivables:
        tile = client.post(P + "/elements/render",
                           json={"kind": "tile", "element": {"measure": measure}}).json()
        assert tile["signoff"]["state"] == "reconciled"
    assert client.get(P + "/watch").json()["open"] == 0
    assert client.post(f"{P}/watch/999999/explain").status_code == 404
    clear_review_cache()


# -- full scale: generator and oracle, no database -------------------------------------------

@pytest.fixture(scope="module")
def full_scale(tmp_path_factory):
    from scripts.sample_ledger import generate

    target = tmp_path_factory.mktemp("full_scale")
    generate(target, 1.0)
    return {folder.name.removeprefix("load_"): FinanceOracle(folder)
            for folder in sorted(target.glob("load_*"))}


def test_the_planted_facts_hold_at_full_scale(full_scale):
    assert sorted(full_scale) == ["2026-10-31", "2026-11-10", "2026-11-17"]
    assert all(o.as_of == date.fromisoformat(k) for k, o in full_scale.items())
    check_planted_facts(full_scale)
