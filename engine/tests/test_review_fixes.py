"""Fixes from the end-to-end review: cash by month, stacked totals, plans that keep the parts
that ran, the brief's units, and figures that say which period they cover."""

from decimal import Decimal

import pytest

from app.contracts import AnalysisPlan, PlannedRequest
from app.dashboards import ChartSpec, check_chart
from app.semantic_model import run_request
from app.workflows import card_period, figures_dataset
from tests.conftest import FULL_ACCESS
from tests.fakes import FakeModels
from tests.test_ask_routes import ask


def number(value):
    return None if value is None else Decimal(str(value))


@pytest.fixture(scope="module")
def model(database):
    from app.domain import registry_model

    return registry_model()


def test_cash_by_month_is_the_month_end_history(loads):
    pub = loads[-1]
    for cash, history in (("CASH_BALANCE", "CASH_CLOSING"),
                          ("FREE_CASH", "FREE_CASH_CLOSING"),
                          ("RESTRICTED_CASH", "RESTRICTED_CASH_CLOSING")):
        got = run_request(pub, {"measures": [cash], "group_by": ["month"],
                                "period": "year_to_date"}, scope=FULL_ACCESS)
        want = run_request(pub, {"measures": [history], "group_by": ["month"],
                                 "period": "year_to_date"}, scope=FULL_ACCESS)
        assert [(r["month"], number(r[cash.lower()])) for r in got["rows"]] == \
            [(r["month"], number(r[history.lower()])) for r in want["rows"]]
        assert got["column_metadata"][cash.lower()]["kind"] == "series"
        assert got["as_at"] is None and len(got["rows"]) == 11


def test_a_total_is_not_stacked_with_its_own_parts(model):
    total = ChartSpec(kind="stacked_bar", measures=["CASH_BALANCE", "FREE_CASH",
                                                    "RESTRICTED_CASH"], group_by=["business"])
    reason = check_chart(model, total)
    assert reason and "counted twice" in reason and "free cash" in reason
    parts = ChartSpec(kind="stacked_bar", measures=["FREE_CASH", "RESTRICTED_CASH"],
                      group_by=["business"])
    assert check_chart(model, parts) is None
    side_by_side = ChartSpec(kind="bar", measures=["CASH_BALANCE", "FREE_CASH"],
                             group_by=["business"])
    assert check_chart(model, side_by_side) is None


class HalfServed(FakeModels):
    """Plans two requests; the second cannot be served even after its repair."""

    def plan(self, payload):
        return AnalysisPlan(title="Cash and a cut that does not exist", route="composed",
                            requests=[PlannedRequest(measures=["CASH_BALANCE"],
                                                     group_by=["business"]),
                                      PlannedRequest(measures=["AR_OPEN"],
                                                     group_by=["vendor"])])

    def structured(self, schema, system, payload):
        if schema is PlannedRequest:
            self.calls += 1
            return PlannedRequest(measures=["AR_OPEN"], group_by=["vendor"])
        return super().structured(schema, system, payload)


def test_a_plan_keeps_the_parts_that_ran_and_names_what_was_left_out(client):
    answer = ask(client, "Cash by business and receivables by vendor", model=HalfServed())
    assert answer["status"] == "succeeded"
    assert [r["measures"] for r in answer["requests"]] == [["CASH_BALANCE"]]
    caveat = answer["narrative"]["caveats"][-1]
    assert caveat.startswith("Left out, as the catalogue cannot serve it:")
    assert "vendor" in caveat


def test_each_figure_in_the_evidence_says_what_it_covers():
    flow = {"label": "Net result", "value": "1", "unit": "AED", "format": "money",
            "kind": "flow", "period": {"label": "Q2 2026"}}
    custom = dict(flow, period={"label": None, "date_from": "2026-04-01",
                                "date_to": "2026-05-15"})
    cash = {"label": "Cash", "value": "1", "unit": "AED", "format": "money", "kind": "balance",
            "as_of": "2026-09-30", "as_at": "2026-09-30", "period": {"label": "Q3 2026"}}
    assert [card_period(c) for c in (flow, custom, cash)] == [
        "Q2 2026", "1 Apr – 15 May 2026", "at 30 Sep 2026"]
    assert figures_dataset([flow])["rows"][0]["period"] == "Q2 2026"


def test_the_brief_writes_a_percentage_task_figure_as_a_percentage():
    from app.ai import narrative_evidence, resolve_narrative
    from app.workflows import table, unit_format

    task = {"title": "Collections", "measure_label": "Collections against plan",
            "state_label": "Open", "owner_name": "Finance", "current_value": "95.9",
            "target_value": "100", "unit": "%", "format": unit_format("%")}
    data = table("Tasks waiting for their figure",
                 ["title", "measure_label", "state_label", "owner_name", "current_value",
                  "target_value", "unit", "format"], [task])
    facts, _, _ = narrative_evidence([data])
    text = resolve_narrative({"headline": "Tasks", "paragraphs": [
        "Collections against plan is at {{D0_R0_CURRENT_VALUE}}% against "
        "{{D0_R0_TARGET_VALUE}}%."]}, facts)["paragraphs"][0]
    assert text == "Collections against plan is at 95.9% against 100.0%."
