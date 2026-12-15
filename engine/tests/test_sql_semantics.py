"""The meaning check for SQL written on the exploratory route.

Every output column gets a unit, a format and a role from the published model, or the query
is refused: unknown columns, mixed units, a month-end balance or an entity-currency amount
added up the wrong way, unnamed or repeated outputs and scalar subqueries.
"""

import pytest

from app.domain import registry_model
from app.errors import ServiceError
from app.query import validate_sql
from app.sql_semantics import inspect_sql


@pytest.fixture(scope="module")
def model():
    return registry_model()


def meaning(model, sql, parameters=None):
    validate_sql(sql, parameters or {}, model=model)
    return inspect_sql(sql, parameters or {}, model=model)


def refused(model, sql):
    with pytest.raises(ServiceError) as error:
        validate_sql(sql, {}, model=model)
    assert error.value.code == "semantic_sql", error.value.message
    return error.value.message


@pytest.mark.parametrize("sql", [
    # SELECT * and unknown columns
    "SELECT * FROM analytics.v_gl",
    "SELECT g.* FROM analytics.v_gl g",
    "SELECT secret_aed FROM analytics.v_gl",
    "SELECT business, SUM(nothing_aed) AS total_aed FROM analytics.v_gl GROUP BY business",
    "SELECT business FROM analytics.v_gl WHERE customer = 'x'",
    "SELECT business, SUM(revenue_aed) AS r FROM analytics.v_gl GROUP BY business "
    "HAVING SUM(open_aed) > 0",
    # AED added to days, or to a count
    "SELECT SUM(open_aed) + SUM(days_overdue) AS nonsense FROM analytics.v_receivables",
    "SELECT SUM(open_aed + days_overdue) AS nonsense FROM analytics.v_receivables",
    "SELECT invoice_no, open_aed - days_overdue AS nonsense FROM analytics.v_receivables",
    "SELECT SUM(open_aed) + COUNT(*) AS nonsense FROM analytics.v_receivables",
    "SELECT SUM(contract_value_aed) + SUM(area_sqft) AS nonsense FROM analytics.v_sales",
    "SELECT COALESCE(SUM(open_aed), COUNT(*)) AS nonsense FROM analytics.v_receivables",
    # Two amounts multiplied together
    "SELECT SUM(open_aed) * SUM(invoice_aed) AS nonsense FROM analytics.v_receivables",
    "SELECT SUM(open_aed * invoice_aed) AS nonsense FROM analytics.v_receivables",
    # A month-end balance summed across months
    "SELECT SUM(closing_balance_aed) AS cash FROM analytics.v_cash_monthly",
    "SELECT business, SUM(closing_balance_aed) AS cash FROM analytics.v_cash_monthly "
    "GROUP BY business",
    "SELECT quarter, SUM(closing_balance_aed) AS cash FROM analytics.v_cash_monthly "
    "GROUP BY quarter",
    "SELECT AVG(closing_balance_aed) AS cash FROM analytics.v_cash_monthly",
    # Entity-currency amounts summed across currencies
    "SELECT SUM(amount_local) AS local_amount FROM analytics.v_gl",
    "SELECT business, SUM(amount_local) AS local_amount FROM analytics.v_gl GROUP BY business",
    # Unnamed and repeated output columns
    "SELECT SUM(revenue_aed) FROM analytics.v_gl",
    "SELECT business, COUNT(*) FROM analytics.v_gl GROUP BY business",
    "SELECT business, COUNT(1) FROM analytics.v_gl GROUP BY business",
    "SELECT business, 1 FROM analytics.v_gl",
    "SELECT business, 'x' FROM analytics.v_gl",
    "SELECT business, business FROM analytics.v_gl GROUP BY business",
    "SELECT SUM(revenue_aed) AS x, SUM(cost_of_sales_aed) AS X FROM analytics.v_gl",
    # Scalar subqueries
    "SELECT (SELECT SUM(revenue_aed) FROM analytics.v_gl) AS revenue FROM analytics.v_sales",
    "SELECT business, (SELECT MAX(contract_value_aed) FROM analytics.v_sales) AS top "
    "FROM analytics.v_gl GROUP BY business",
], ids=lambda s: s[:50])
def test_meaningless_sql_is_refused(model, sql):
    refused(model, sql)


@pytest.mark.parametrize("sql,expected", [
    ("SELECT business, SUM(revenue_aed) - SUM(cost_of_sales_aed) AS gross_margin_aed "
     "FROM analytics.v_gl GROUP BY business",
     {"business": (None, "text", "dimension"), "gross_margin_aed": ("AED", "money", "measure")}),
    ("SELECT project_name, 100 * SUM(collected_aed) / NULLIF(SUM(due_aed), 0) AS collected_pct "
     "FROM analytics.v_collections GROUP BY project_name",
     {"collected_pct": ("%", "percent", "measure")}),
    ("SELECT business, ROUND(100 * SUM(collected_aed) / NULLIF(SUM(due_aed), 0), 1) AS pct "
     "FROM analytics.v_collections GROUP BY business",
     {"pct": ("%", "percent", "measure")}),
    ("SELECT CASE WHEN days_overdue = 0 THEN 'Not due' WHEN days_overdue <= 30 THEN '1-30 days' "
     "WHEN days_overdue <= 90 THEN '31-90 days' ELSE 'Over 90 days' END AS bucket, "
     "SUM(open_aed) AS open_aed FROM analytics.v_receivables GROUP BY 1",
     {"bucket": (None, "text", "dimension"), "open_aed": ("AED", "money", "measure")}),
    ("SELECT invoice_no, due_date - invoice_date AS terms FROM analytics.v_receivables LIMIT 20",
     {"invoice_no": (None, "text", "key"), "terms": ("days", "number", "measure")}),
    ("SELECT customer, AVG(due_date - invoice_date) AS average_terms FROM analytics.v_receivables "
     "GROUP BY customer", {"average_terms": ("days", "number", "measure")}),
    ("SELECT business, ABS(SUM(amount_aed)) AS gross_aed, ROUND(SUM(receipt_aed), 0) AS in_aed, "
     "COALESCE(SUM(payment_aed), 0) AS out_aed, GREATEST(SUM(amount_aed), 0) AS surplus_aed "
     "FROM analytics.v_cash_movements GROUP BY business",
     {"gross_aed": ("AED", "money", "measure"), "in_aed": ("AED", "money", "measure"),
      "out_aed": ("AED", "money", "measure"), "surplus_aed": ("AED", "money", "measure")}),
    ("WITH by_month AS (SELECT month, SUM(revenue_aed) AS revenue_aed FROM analytics.v_gl "
     "GROUP BY month) SELECT month, revenue_aed FROM by_month ORDER BY month",
     {"month": (None, "date", "date"), "revenue_aed": ("AED", "money", "measure")}),
    ("SELECT month, SUM(SUM(amount_aed)) OVER (ORDER BY month) AS running_aed "
     "FROM analytics.v_cash_movements GROUP BY month ORDER BY month",
     {"running_aed": ("AED", "money", "measure")}),
    ("SELECT COUNT(DISTINCT customer) AS customers FROM analytics.v_receivables",
     {"customers": (None, "number", "measure")}),
    ("SELECT month, SUM(closing_balance_aed) AS cash_aed FROM analytics.v_cash_monthly "
     "GROUP BY month", {"cash_aed": ("AED", "money", "measure")}),
    ("SELECT currency, SUM(amount_local) AS local_amount FROM analytics.v_gl GROUP BY currency",
     {"local_amount": ("entity currency", "number", "measure")}),
    ("SELECT business FROM analytics.v_gl UNION SELECT business FROM analytics.v_sales",
     {"business": (None, "text", "dimension")}),
], ids=lambda s: s[:50] if isinstance(s, str) else "")
def test_finance_arithmetic_is_accepted_with_its_unit(model, sql, expected):
    columns = meaning(model, sql)
    for name, (unit, fmt, role) in expected.items():
        assert (columns[name]["unit"], columns[name]["format"],
                columns[name]["semantic_role"]) == (unit, fmt, role), name


def test_accepted_sql_runs_on_the_load(loads):
    """The meaning check accepts SQL PostgreSQL can run, with the inferred units."""
    from app.query import execute_query

    full = {"allowed_businesses": "*", "allowed_projects": "*"}
    for sql, column, unit in [
        ("SELECT month, SUM(SUM(amount_aed)) OVER (ORDER BY month) AS running_aed "
         "FROM analytics.v_cash_movements GROUP BY month ORDER BY month", "running_aed", "AED"),
        ("SELECT CASE WHEN days_overdue = 0 THEN 'Not due' ELSE 'Overdue' END AS bucket, "
         "SUM(open_aed) AS open_aed FROM analytics.v_receivables GROUP BY 1", "open_aed", "AED"),
        ("SELECT invoice_no, due_date - invoice_date AS terms FROM analytics.v_receivables "
         "LIMIT 5", "terms", "days"),
        ("SELECT business, 100 * SUM(collected_aed) / NULLIF(SUM(due_aed), 0) AS pct "
         "FROM analytics.v_collections GROUP BY business", "pct", "%"),
        ("WITH m AS (SELECT month AS m, closing_balance_aed AS c FROM analytics.v_cash_monthly) "
         "SELECT m, SUM(c) AS cash FROM m GROUP BY m", "cash", "AED"),
    ]:
        result = execute_query(sql, {}, loads[-1], scope=full)
        assert result["rows"], sql
        assert result["column_metadata"][column]["unit"] == unit, sql


# ------------------------------------------------------------ regressions

@pytest.mark.parametrize("sql", [
    "SELECT month, SUM(closing_balance_aed) AS cash FROM analytics.v_cash_monthly GROUP BY 1",
    "SELECT month AS m, SUM(closing_balance_aed) AS cash FROM analytics.v_cash_monthly GROUP BY m",
    "WITH x AS (SELECT month AS m, closing_balance_aed AS c FROM analytics.v_cash_monthly) "
    "SELECT m, SUM(c) AS cash FROM x GROUP BY m",
    "SELECT month, account_type, SUM(SUM(closing_balance_aed)) OVER (PARTITION BY month) AS share "
    "FROM analytics.v_cash_monthly GROUP BY month, account_type",
], ids=lambda s: s[:50])
def test_grouping_by_month_is_seen_by_position_alias_and_cte(model, sql):
    """Regression: GROUP BY 1, GROUP BY an alias and a renamed CTE column were not seen as
    grouping by month, so a correct month-end query was refused."""
    assert meaning(model, sql)


@pytest.mark.parametrize("sql", [
    "SELECT date_trunc('quarter', month) AS q, SUM(closing_balance_aed) AS cash "
    "FROM analytics.v_cash_monthly GROUP BY 1",
    "WITH x AS (SELECT date_trunc('quarter', month) AS q, closing_balance_aed AS c "
    "FROM analytics.v_cash_monthly) SELECT q, SUM(c) AS cash FROM x GROUP BY q",
    "WITH x AS (SELECT month, SUM(closing_balance_aed) AS c FROM analytics.v_cash_monthly "
    "GROUP BY month) SELECT SUM(c) AS cash FROM x",
    "SELECT month, SUM(SUM(closing_balance_aed)) OVER (ORDER BY month) AS running "
    "FROM analytics.v_cash_monthly GROUP BY month",
    "WITH x AS (SELECT currency, SUM(amount_local) AS a FROM analytics.v_gl GROUP BY currency) "
    "SELECT SUM(a) AS everything FROM x",
], ids=lambda s: s[:50])
def test_month_end_and_currency_rules_hold_through_ctes_and_windows(model, sql):
    """Regression: grouping by an expression of month, a CTE, or a running window must not let
    month-end balances or entity-currency amounts be added together."""
    refused(model, sql)


def test_a_cte_result_can_be_aggregated_again(model):
    """Regression: an average of monthly totals from a CTE was refused as a nested aggregate."""
    columns = meaning(model, "WITH m AS (SELECT month, SUM(revenue_aed) AS revenue_aed "
                             "FROM analytics.v_gl GROUP BY month) "
                             "SELECT AVG(revenue_aed) AS average_month_aed FROM m")
    assert columns["average_month_aed"]["unit"] == "AED"
    assert columns["average_month_aed"]["grain"] == "aggregate"
    rows = meaning(model, "WITH m AS (SELECT month, SUM(revenue_aed) AS revenue_aed "
                          "FROM analytics.v_gl GROUP BY month) SELECT month, revenue_aed FROM m")
    assert {c["grain"] for c in rows.values()} == {"aggregate"}


def test_percent_needs_the_numerator_scaled_by_a_hundred(model):
    """Regression: any literal 100 in the numerator, even in a condition, made a ratio a %."""
    columns = meaning(model, "SELECT SUM(CASE WHEN days_overdue > 100 THEN open_aed ELSE 0 END) "
                             "/ NULLIF(SUM(open_aed), 0) AS share FROM analytics.v_receivables")
    assert (columns["share"]["unit"], columns["share"]["format"]) == ("ratio", "number")
    columns = meaning(model, "SELECT SUM(collected_aed) / NULLIF(SUM(due_aed), 0) * 100 AS pct, "
                             "100 * COUNT(DISTINCT customer) / COUNT(*) AS customer_pct, "
                             "SUM(shortfall_aed) / COUNT(*) AS average_aed "
                             "FROM analytics.v_collections")
    assert columns["pct"]["unit"] == "%"
    assert columns["customer_pct"]["unit"] == "%"
    assert columns["average_aed"]["unit"] == "AED"


def test_union_sides_must_share_units(model):
    """Regression: a UNION could put AED on one side and a count on the other."""
    refused(model, "SELECT SUM(open_aed) AS v FROM analytics.v_receivables "
                   "UNION ALL SELECT COUNT(*) AS v FROM analytics.v_receivables")
    refused(model, "SELECT SUM(open_aed) AS v FROM analytics.v_receivables "
                   "UNION ALL SELECT SUM(days_overdue) AS v FROM analytics.v_receivables")
    columns = meaning(model, "SELECT 'Receipts' AS kind, SUM(receipt_aed) AS amount_aed "
                             "FROM analytics.v_cash_movements UNION ALL SELECT 'Payments' AS kind, "
                             "SUM(payment_aed) AS amount_aed FROM analytics.v_cash_movements")
    assert columns["amount_aed"]["unit"] == "AED"
    assert columns["amount_aed"]["grain"] == "aggregate"


def test_subquery_columns_are_checked(model):
    """Regression: an unknown column inside a WHERE subquery reached the database."""
    refused(model, "SELECT business FROM analytics.v_gl WHERE EXISTS "
                   "(SELECT 1 FROM analytics.v_sales WHERE no_such_column = 1)")
    refused(model, "SELECT business FROM analytics.v_gl WHERE project IN "
                   "(SELECT project FROM analytics.v_sales WHERE customer_code = 'x')")
    assert meaning(model, "SELECT business, SUM(revenue_aed) AS revenue_aed FROM analytics.v_gl g "
                          "WHERE EXISTS (SELECT 1 FROM analytics.v_sales s "
                          "WHERE s.project = g.project AND s.contract_value_aed > 0) "
                          "GROUP BY business")


def test_labels_come_from_the_model(model):
    """Regression: SUM(open_aed) AS open_aed was labelled 'Open', not the column's label, and
    a _pct suffix was dropped."""
    columns = meaning(model, "SELECT customer, SUM(open_aed) AS open_aed, "
                             "COUNT(*) AS invoices, 100 * SUM(overdue_aed) / "
                             "NULLIF(SUM(open_aed), 0) AS overdue_pct, SUM(overdue_aed) AS late "
                             "FROM analytics.v_receivables GROUP BY customer")
    assert columns["customer"]["label"] == "Customer"
    assert columns["open_aed"]["label"] == "Outstanding"
    assert columns["invoices"]["label"] == "Invoices"
    assert columns["overdue_pct"]["label"] == "Overdue %"
    assert columns["late"]["label"] == "Late"
    assert meaning(model, "SELECT business, SUM(revenue_aed) - SUM(cost_of_sales_aed) "
                          "AS gross_margin_aed FROM analytics.v_gl GROUP BY business"
                   )["gross_margin_aed"]["label"] == "Gross margin"


def test_grain_and_sources_are_reported(model):
    columns = meaning(model, "SELECT invoice_no, open_aed FROM analytics.v_receivables LIMIT 5")
    assert columns["open_aed"]["grain"] == "row"
    assert columns["open_aed"]["source_columns"] == ["v_receivables.open_aed"]
    assert columns["open_aed"]["kind"] == "balance"
    grouped = meaning(model, "SELECT business, SUM(receipt_aed) AS receipt_aed "
                             "FROM analytics.v_cash_movements GROUP BY business")
    assert grouped["receipt_aed"]["grain"] == "aggregate"
    assert grouped["receipt_aed"]["kind"] == "flow"
    assert grouped["receipt_aed"]["review_status"] == "exploratory"


def test_unaliased_outputs_are_named_as_postgresql_names_them(model):
    """Regression: COUNT(*), COUNT(1) and literals were named '*', '1' or the literal text,
    while PostgreSQL names them count or ?column?, so metadata and rows disagreed."""
    assert "*" not in str(refused(model, "SELECT COUNT(*) FROM analytics.v_gl"))
    columns = meaning(model, "SELECT CAST(month AS text), COUNT(*) AS lines "
                             "FROM analytics.v_gl GROUP BY 1")
    assert list(columns) == ["month", "lines"]
