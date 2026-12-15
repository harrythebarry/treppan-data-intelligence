"""Charts proposed over exploratory SQL are checked; a bad chart never hides a good result."""

import pytest

from app.choices import clarify
from app.db import publication
from app.errors import ServiceError
from app.query import execute_query
from app.workflows import validate_charts

SQL = ("SELECT project_name AS project, SUM(open_aed) AS open_aed, SUM(overdue_aed) AS overdue_aed,"
       " ROUND(100 * SUM(overdue_aed) / NULLIF(SUM(open_aed), 0), 1) AS overdue_pct "
       "FROM analytics.v_receivables GROUP BY project_name ORDER BY open_aed DESC")


@pytest.fixture
def dataset(database):
    return execute_query(SQL, {}, publication(), route="exploratory")


def chart(**values):
    return dict({"title": "Untrusted title", "kind": "bar", "dataset_index": 0, "x": "project",
                 "y": ["open_aed"], "series": None, "line": [], "unit": None}, **values)


def test_valid_charts_take_titles_and_units_from_metadata(dataset):
    charts = validate_charts({"charts": [chart(), chart(kind="combo", y=["open_aed",
                                                                         "overdue_pct"],
                                                         line=["overdue_pct"])]}, [dataset])
    assert charts[0]["title"].startswith("Outstanding") and charts[0]["unit"] == "AED"
    assert charts[0]["spec"] is None and charts[0]["data"]["query_id"]
    assert charts[1]["kind"] == "combo" and charts[1]["unit"] is None


def test_mixed_units_split_into_one_chart_per_unit(dataset):
    charts = validate_charts({"charts": [chart(y=["open_aed", "overdue_pct"])]}, [dataset])
    assert [c["y"] for c in charts] == [["open_aed"], ["overdue_pct"]]


@pytest.mark.parametrize("bad", [
    chart(x="invented"),
    chart(kind="waterfall"),
    chart(kind="donut", y=["open_aed", "overdue_aed"]),
    chart(kind="combo", y=["open_aed"], line=["open_aed"]),
    chart(dataset_index=3),
    chart(y=["project"]),
])
def test_unsuitable_charts_are_refused(dataset, bad):
    with pytest.raises(ServiceError) as error:
        validate_charts({"charts": [bad]}, [dataset])
    assert error.value.code == "invalid_chart"


def test_no_chart_means_tables(dataset):
    tables = validate_charts({"charts": []}, [dataset, dataset])
    assert [t["kind"] for t in tables] == ["table", "table"]


def test_generic_clarification_offers_no_invented_choices(database):
    state = {"question": "Show receivables", "publication": publication(), "filters": {}}
    result = clarify(state, "That calculation could not be verified.", ["Show receivables"])
    assert result["choices"] == [] and result["options"] == ["Show receivables"]
    periods = clarify(state, "Which period would you like?")
    assert "Year to date" in [c["label"] for c in periods["choices"]]
    assert periods["choices"][0]["filters"].keys() == {"period"}
