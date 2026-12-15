"""Every widget of the stored library, in every shape, equals the independent oracle; filters,
comparison and notes say what was applied."""

from datetime import date
from decimal import Decimal

import pytest

from app.domain import registry_model
from app.modules.figures import service
from app.modules.figures.widgets import library
from app.platform.actor import current_actor
from tests.figures.test_figures import dec

D = "/api/data/v1"
LIBRARY = library(registry_model())
SCOPED = {"businesses": ["Development"], "projects": ["TRT", "MMG"]}


@pytest.fixture
def oracle(oracles, loads):
    return oracles[str(loads[-1]["as_of"])]


def shown(dimension, key):
    """An oracle key as a widget labels it: a month as "Dec 2025", a week by its first day."""
    if key is None:
        return "No " + dimension.replace("_", " ")
    if dimension in ("month", "due_month") and not isinstance(key, date):
        key = date.fromisoformat(str(key))
    if dimension == "due_week":
        key = date.fromisoformat(str(key))
        return f"{key.day} {key.strftime('%b %Y')}"
    return key.strftime("%b %Y") if isinstance(key, date) else str(key)


def wanted(oracle, widget, measure, period=None, scope=None):
    element = widget["spec"]["element"]
    group = [*element.get("group_by", []), *([element["series"]] if element.get("series") else [])]
    kind = registry_model().measures[measure]["kind"]
    chosen = period or element.get("period") or (
        "year_to_date" if kind == "flow" and widget["type"] == "kpi" else None)
    found = oracle.value(measure, filters=element.get("filters"), group_by=group or None,
                         period=chosen, scope=scope)
    if not group:
        return found
    out = {tuple(shown(d, k) for d, k in zip(group, key, strict=True)): dec(v) for key, v in found.items()}
    assert len(out) == len(found), f"{widget['id']}: two rows share a label"
    return out


def cells(data):
    """Every measured value in a widget's data."""
    kind = data["kind"]
    if kind == "kpi":
        f = data["figure"]
        return [f["value"], f["prev"], f.get("change"), *f["trend"]]
    if kind == "bar":
        return [v for r in data["rows"] for v in (r["value"], r.get("compare"))]
    if kind == "columns":
        return data["values"]
    if kind == "line":
        return [v for s in data["series"] for v in s["values"]]
    if kind == "table":
        return [r[c["key"]] for r in data["rows"] for c in data["columns"] if c.get("format")]
    return []


def check(data, widget, oracle, scope=None):
    # The app's types say number: an amount sent as text would break its arithmetic.
    assert all(v is None or type(v) in (int, float) for v in cells(data)), "a value is not a number"
    element = widget["spec"]["element"]
    measures = element.get("measures") or [element["measure"]]
    kind = data["kind"]
    assert kind == widget["type"]
    if kind == "kpi":
        assert dec(data["figure"]["value"]) == wanted(oracle, widget, measures[0], scope=scope)
        return 1
    if kind in ("bar", "columns"):
        want = {k[0]: v for k, v in wanted(oracle, widget, measures[0], scope=scope).items()
                if v is not None or kind == "columns"}
        got = {r["label"]: dec(r["value"]) for r in data["rows"]} if kind == "bar" else dict(
            zip(data["labels"], map(dec, data["values"]), strict=True))
        assert got.items() <= want.items()
        assert len(got) == min(len(want), element.get("limit") or 10 ** 6)
        return len(got)
    if kind == "line":
        by_name = {registry_model().measures[m]["label"]: m for m in measures}
        for series in data["series"]:
            want = {k[0]: v for k, v in wanted(oracle, widget, by_name[series["name"]],
                                               scope=scope).items()}
            got = dict(zip(data["labels"], map(dec, series["values"]), strict=True))
            # A week with receipts and no payments is on the axis, and empty on the payments line.
            assert {k: v for k, v in got.items() if v is not None} == {
                k: v for k, v in want.items() if v is not None}
        return len(data["labels"])
    if kind == "table":
        keys = element["group_by"]
        assert len({r[data["rowKey"]] for r in data["rows"]}) == len(data["rows"])
        if element.get("series"):
            want = wanted(oracle, widget, measures[0], scope=scope)
            got = {(*(r[k] for k in keys), c["label"]): dec(r[c["key"]])
                   for r in data["rows"] for c in data["columns"] if c["key"].startswith("s:")
                   if r[c["key"]] is not None}
            assert got.items() <= want.items()
            return len(got)
        for m in measures:
            want = wanted(oracle, widget, m, scope=scope)
            for r in data["rows"]:
                assert dec(r[m.lower()]) == want.get(tuple(r[k] for k in keys)), (m, r)
            if not element.get("limit"):
                assert {tuple(r[k] for k in keys) for r in data["rows"]} >= set(want)
        return len(data["rows"])
    want = wanted(oracle, widget, measures[0], scope=scope)
    if kind == "list":
        assert {i["name"]: i["state"] for i in data["items"]} == {
            k[0]: "Open" if v else "Closed" for k, v in want.items()}
        assert data["done"] == sum(1 for v in want.values() if not v)
        assert data["total"] == len(want)
        return data["total"]
    assert {(i["id"].rsplit(":", 1)[0], i["due"]) for i in data["items"]} == {
        k for k, v in want.items() if v}
    return len(data["items"])


@pytest.mark.parametrize("kind", ["kpi", "bar", "line", "columns", "table", "list", "checklist"])
def test_every_widget_of_a_shape_equals_the_oracle(client, oracle, kind):
    chosen = [w for w in LIBRARY if w["type"] == kind]
    assert chosen
    wrong, points = [], 0
    for widget in chosen:
        try:
            points += check(service.widget_data(current_actor(), widget["id"]), widget, oracle)
        except Exception as error:  # every wrong widget is listed, not only the first
            wrong.append((widget["id"], type(error).__name__, str(error)[:300]))
    assert not wrong, wrong
    assert points >= len(chosen) or kind in ("list", "checklist")


def test_widgets_are_cut_to_two_projects_of_one_business_exactly(client, oracle):
    from dataclasses import replace

    from app.platform.actor import ScopeGrant

    actor = replace(current_actor(), scope=(ScopeGrant("Development", ("TRT", "MMG")),))
    ids = ("w-ar-open", "w-receivables-ageing-by-project", "w-receivables-collections-by-project",
           "w-receivables-collections-by-month", "w-receivables-overdue-customers")
    for widget in (w for w in LIBRARY if w["id"] in ids):
        assert check(service.widget_data(actor, widget["id"]), widget, oracle, scope=SCOPED)


def test_page_filters_cut_a_chart_and_a_filter_that_cannot_apply_is_said(client, oracle):
    path = D + "/widgets/w-receivables-collections-by-project/data"
    data = client.get(path, params={"project": "Treppan Tower", "period": "last_quarter"}).json()
    assert [r["label"] for r in data["rows"]] == ["Treppan Tower"]
    assert dec(data["rows"][0]["value"]) == oracle.value(
        "COLLECTIONS_VS_PLAN", period="last_quarter", page={"project": "TRT"})
    vat = client.get(D + "/widgets/w-vat-net-vat-by-period/data",
                     params={"project": "Treppan Tower"})
    assert vat.status_code == 200
    table = next(w for w in LIBRARY if w["type"] == "table" and w["kpi"] == "NET_VAT")
    said = client.get(f"{D}/widgets/{table['id']}/data", params={"project": "Treppan Tower"}).json()
    assert "Not narrowed by project" in said["note"]
    other = client.get(path, params={"cross": "Investor"}).json()
    assert "Not narrowed to Investor" in other["note"]
    tile = client.get(D + "/widgets/w-ar-open/data", params={"cross": "Treppan Tower"}).json()
    assert tile["figure"]["slice"] == "Treppan Tower"
    assert dec(tile["figure"]["value"]) == oracle.value("AR_OPEN", page={"project": "TRT"})


def test_compare_with_last_year_gives_the_same_dates_a_year_earlier(client, oracle):
    data = client.get(D + "/widgets/w-overview-result-by-business/data",
                      params={"compare": "last_year"}).json()
    end = oracle.as_of
    before = oracle.value("NET_RESULT", group_by=["business"], date_from=date(end.year - 1, 1, 1),
                          date_to=last_year(end))
    assert {r["label"]: dec(r["compare"]) for r in data["rows"] if "compare" in r} == {
        k[0]: v for k, v in before.items()}
    assert "Muted: the same dates last year" in data["note"]
    plain = client.get(D + "/widgets/w-overview-result-by-business/data").json()
    assert not any("compare" in r for r in plain["rows"])


def last_year(day):
    from app.oracle import last_of_month

    earlier = date(day.year - 1, day.month, min(day.day, 28))
    return last_of_month(earlier) if day == last_of_month(day) else earlier.replace(day=day.day)


def test_a_filtered_tile_is_compared_and_labelled_with_its_own_filter(client, oracle):
    tile = next(w for w in LIBRARY if w["type"] == "kpi" and w["spec"]["element"].get("filters")
                and w["kpi"] == "AR_OPEN")
    figure = client.get(f"{D}/widgets/{tile['id']}/data").json()["figure"]
    assert dec(figure["value"]) == wanted(oracle, tile, "AR_OPEN")
    if figure["prev"] is not None:
        assert dec(figure["change"]) == dec(figure["value"]) - dec(figure["prev"])
    assert figure["trend"] == []


def test_the_library_is_stored_once_and_paged(client):
    first = client.get(D + "/widgets", params={"limit": 100}).json()
    ids, cursor = [w["id"] for w in first["items"]], first["next"]
    while cursor:
        page = client.get(D + "/widgets", params={"limit": 100, "cursor": cursor}).json()
        ids += [w["id"] for w in page["items"]]
        cursor = page["next"]
    assert ids == [w["id"] for w in LIBRARY]
    one = client.get(D + "/widgets/w-free-cash").json()
    assert one == {"id": "w-free-cash", "type": "kpi", "title": "Free cash", "kpi": "FREE_CASH",
                   "request": {"kpi": "FREE_CASH", "slice": "Group"}, "route": "certified",
                   "domain": "cash", "visible": True}
    assert client.get(D + "/widgets/w-nope").status_code == 404


def test_a_cell_that_a_spreadsheet_would_run_is_kept_as_text():
    from app.modules.figures.adapter import csv_rows

    rows = csv_rows({"kind": "bar", "rows": [{"label": "=HYPERLINK(1)", "value": Decimal("-2")}]})
    assert rows[1] == ["'=HYPERLINK(1)", Decimal("-2")]
