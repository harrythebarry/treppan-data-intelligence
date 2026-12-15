"""Drill to the rows behind every figure: the rows add up, the breakdowns add up, the export
matches, at every level of the drill path."""

import csv
import re
from decimal import Decimal
from io import StringIO

import pytest

from app.semantic_model import drill

P = "/api/v1"
PAGE = 1000


def number(value):
    return Decimal(0) if value in (None, "") else Decimal(str(value))


@pytest.fixture(scope="module")
def model(database):
    from app.domain import registry_model

    return registry_model()


@pytest.fixture(scope="module")
def latest(database):
    from app.db import publications

    return publications()[-1]


def base_filters(model, measure_id, pub):
    """A month-end balance is drilled for one month: the load's own."""
    if model.measures[measure_id]["kind"] == "series":
        return {"month": pub["as_of"].replace(day=1).isoformat()}
    return {}


def additive_column(model, measure_id):
    """The column a plain SUM(col) adds up, '*' for COUNT(*), or None for anything else."""
    expression = model.measures[measure_id]["expression"]
    if expression == "COUNT(*)":
        return "*"
    match = re.fullmatch(r"SUM\((\w+)\)", expression)
    return match.group(1) if match else None


def all_rows(pub, measure_id, filters, **kwargs):
    first = drill(pub, measure_id, filters, limit=PAGE, offset=0, **kwargs)
    rows, offset = list(first["rows"]["rows"]), PAGE
    while offset < first["row_total"]:
        rows += drill(pub, measure_id, filters, limit=PAGE, offset=offset, **kwargs)["rows"]["rows"]
        offset += PAGE
    assert len(rows) == first["row_total"]
    return first, rows


def check_rows_add_up(model, pub, measure_id, filters, **kwargs):
    first, rows = all_rows(pub, measure_id, filters, **kwargs)
    column = additive_column(model, measure_id)
    figure = number(first["value"])
    if column == "*" or (column and column not in model.measures[measure_id]["drill_columns"]
                         and model.columns(model.measures[measure_id]["view"])[column]["role"]
                         == "count"):
        assert first["row_total"] == figure, measure_id
    elif column:
        assert column in model.measures[measure_id]["drill_columns"], measure_id
        assert sum(number(r[column]) for r in rows) == figure, (measure_id, filters)
    elif measure_id == "GROSS_MARGIN":
        assert sum(number(r["revenue_aed"]) - number(r["cost_of_sales_aed"]) for r in rows) \
            == figure
    elif measure_id == "AR_OVERDUE_90":
        assert sum(number(r["open_aed"]) for r in rows) == figure
    return first, rows


def test_drill_works_for_every_measure_and_its_rows_add_up(model, latest):
    for measure_id in model.measures:
        first, _ = check_rows_add_up(model, latest, measure_id,
                                     base_filters(model, measure_id, latest))
        assert first["measure"]["id"] == measure_id and first["measure"]["signoff"]
        assert first["drill_path"] == [d for d in model.measures[measure_id]["drill_path"]
                                       if d not in base_filters(model, measure_id, latest)]


def test_drilled_rows_add_up_with_one_filter_and_a_period(model, latest):
    for measure_id, measure in model.measures.items():
        if not additive_column(model, measure_id):
            continue
        filters = base_filters(model, measure_id, latest)
        top = drill(latest, measure_id, filters, breakdown=measure["drill_path"][0], limit=1)
        values = [r[measure["drill_path"][0]] for r in top["breakdown"]["rows"]
                  if r[measure["drill_path"][0]] is not None]
        check_rows_add_up(model, latest, measure_id,
                          dict(filters, **{measure["drill_path"][0]: values[0]}))
        if measure["kind"] == "flow":
            check_rows_add_up(model, latest, measure_id, filters, period="year_to_date")


def test_a_month_end_balance_is_drilled_for_one_month(client):
    response = client.post(P + "/drill", json={"measure": "CASH_CLOSING"})
    assert response.status_code == 422
    assert "month-end balance" in response.json()["error"]["message"]


def test_breakdowns_add_up_at_every_level_of_the_drill_path(model, latest):
    for measure_id, measure in model.measures.items():
        if not additive_column(model, measure_id):
            continue
        filters = base_filters(model, measure_id, latest)
        figure = number(drill(latest, measure_id, filters, limit=1)["value"])
        for dimension in measure["drill_path"]:
            if dimension in filters:
                continue
            step = drill(latest, measure_id, filters, breakdown=dimension, limit=1)
            breakdown = step["breakdown"]
            assert not breakdown["truncated"], (measure_id, dimension)
            name = measure_id.lower()
            assert sum(number(r[name]) for r in breakdown["rows"]) == figure, (
                measure_id, filters, dimension)
            assert number(step["value"]) == figure
            chosen = next((r for r in breakdown["rows"] if r[dimension] is not None), None)
            if chosen is None:
                break
            filters = dict(filters, **{dimension: chosen[dimension]})
            figure = number(chosen[name])
            assert number(drill(latest, measure_id, filters, limit=1)["value"]) == figure
        check_rows_add_up(model, latest, measure_id, filters)


def test_paging_through_the_api_returns_every_row_once(client):
    body = {"measure": "AR_OPEN", "limit": 37, "offset": 0}
    first = client.post(P + "/drill", json=body).json()
    rows, seen = [], set()
    while body["offset"] < first["row_total"]:
        page = client.post(P + "/drill", json=body).json()["rows"]["rows"]
        rows += page
        seen |= {r["invoice_no"] for r in page}
        body["offset"] += 37
    assert len(rows) == len(seen) == first["row_total"]
    assert sum(Decimal(r["open_aed"]) for r in rows) == Decimal(first["value"])
    assert all(isinstance(r["open_aed"], str) for r in rows)
    # Ties on the drill order (lines of one day share their age) still page once each.
    body = {"measure": "UNRECONCILED_LINES", "limit": 3, "offset": 0}
    first = client.post(P + "/drill", json=body).json()
    keys = []
    while body["offset"] < first["row_total"]:
        page = client.post(P + "/drill", json=body).json()["rows"]["rows"]
        keys += [tuple(r.values()) for r in page]
        body["offset"] += 3
    assert len(keys) == len(set(keys)) == first["row_total"] == int(first["value"]) > 3


@pytest.mark.parametrize("measure,filters", [
    ("AR_OVERDUE", {"project": "Lake Central"}),
    ("UNRECONCILED_AMOUNT", {}),
    ("CASH_RECEIPTS", {"month": "2026-10-01"}),
    ("VAT_BLOCKED", {}),
])
def test_the_export_has_the_same_rows_as_the_json(client, measure, filters):
    body = {"measure": measure, "filters": filters, "limit": 200}
    data = client.post(P + "/drill", json=body).json()
    assert data["row_total"] <= 200
    export = client.post(P + "/drill/export", json=body)
    assert export.status_code == 200 and export.headers["content-type"].startswith("text/csv")
    table = list(csv.reader(StringIO(export.text)))
    columns = data["rows"]["columns"]
    assert table[0] == [data["rows"]["column_metadata"][c]["label"] for c in columns]
    assert table[1:] == [["" if r[c] is None else str(r[c]) for c in columns]
                         for r in data["rows"]["rows"]]


@pytest.mark.parametrize("measure,filters", [
    ("COLLECTIONS_PLAN", {"month": "2026-10-01"}),
    ("COLLECTIONS_ACTUAL", {"month": "2026-10-01", "project": "Treppan Tower"}),
    ("AR_OPEN", {"due_month": "2026-09-01"}),
    ("SCHEDULED_PAYMENTS", {"due_week": "2026-11-16"}),
    ("CASH_CLOSING", {"month": "2026-06-01"}),
    ("NET_RESULT", {"month": ["2026-09-01", "2026-10-01"]}),
])
def test_date_valued_dimension_filters(model, latest, oracles, measure, filters):
    first, _ = check_rows_add_up(model, latest, measure, filters)
    want = oracles[str(latest["as_of"])].value(measure, filters=filters)
    assert number(first["value"]) == want and want != 0


def test_drill_keeps_the_measure_condition_and_the_page_scope(client, oracles, loads):
    oracle = oracles[str(loads[-1]["as_of"])]
    body = {"measure": "COLLECTIONS_SHORTFALL", "period": "this_quarter",
            "page_filters": {"business": "Development"}, "limit": 200}
    data = client.post(P + "/drill", json=body).json()
    assert Decimal(data["value"]) == oracle.value("COLLECTIONS_SHORTFALL", period="this_quarter",
                                                  page={"business": "Development"})
    assert data["period"]["date_from"] == "2026-10-01"
    assert all(Decimal(r["shortfall_aed"]) > 0 for r in data["rows"]["rows"])
    assert all(r["due_date"] <= str(loads[-1]["as_of"]) for r in data["rows"]["rows"])
    hospitality = client.post(P + "/drill", headers={"X-Syncra-Persona": "hospitality_head"},
                              json={"measure": "CASH_BALANCE", "breakdown": "business"}).json()
    assert {r["business"] for r in hospitality["breakdown"]["rows"]} == {"Hospitality"}
    assert Decimal(hospitality["value"]) == oracle.value(
        "CASH_BALANCE", scope=oracle.scope_of("hospitality_head"))
