"""The structural SQL guard and the database boundary behind it.

What may be read is decided twice: the guard refuses anything but one SELECT on the approved
views, and the reader role can read nothing else. Access and filters live in the views, so a
query cannot widen its own scope.
"""

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.domain import registry_model
from app.errors import ServiceError
from app.query import validate_sql


@pytest.fixture(scope="module")
def model():
    return registry_model()


def refused(model, sql, parameters=None):
    with pytest.raises(ServiceError) as error:
        validate_sql(sql, parameters or {}, model=model)
    return error.value


@pytest.mark.parametrize("sql", [
    "INSERT INTO analytics.v_gl(entry_id) VALUES (1)",
    "UPDATE analytics.v_gl SET debit_aed = 0",
    "DELETE FROM analytics.v_gl",
    "TRUNCATE analytics.fact_gl_entry",
    "DROP VIEW analytics.v_gl",
    "CREATE TABLE analytics.copy AS SELECT business FROM analytics.v_gl",
    "ALTER TABLE analytics.fact_gl_entry ADD COLUMN note text",
    "GRANT SELECT ON analytics.fact_gl_entry TO PUBLIC",
    "SELECT business INTO stolen FROM analytics.v_gl",
    "WITH gone AS (DELETE FROM app.messages RETURNING id) SELECT id FROM gone",
    "SELECT business FROM analytics.v_gl; DELETE FROM app.messages",
    "SELECT business FROM analytics.v_gl FOR UPDATE",
], ids=lambda s: s[:40])
def test_writes_and_ddl_are_refused(model, sql):
    assert refused(model, sql).code == "unsafe_sql"


@pytest.mark.parametrize("sql", [
    "SELECT g.business, SUM(g.debit_aed) AS debit_aed FROM analytics.v_gl g "
    "JOIN analytics.v_sales s ON s.business = g.business GROUP BY g.business",
    "SELECT g.business FROM analytics.v_gl g, analytics.v_sales s",
    "SELECT g.business FROM analytics.v_gl g LEFT JOIN analytics.v_receivables r "
    "ON r.business = g.business",
    "SELECT business FROM analytics.v_gl CROSS JOIN analytics.v_entities",
], ids=lambda s: s[:40])
def test_joins_are_refused(model, sql):
    assert refused(model, sql).code == "unsafe_sql"


@pytest.mark.parametrize("sql", [
    "SELECT entry_id FROM analytics.fact_gl_entry",
    "SELECT SUM(debit_aed) AS debit_aed FROM analytics.fact_gl_entry",
    "SELECT amount_aed FROM analytics.fact_bank_txn",
    "SELECT entity_code FROM analytics.dim_entity",
    "SELECT business FROM analytics._entities",
    "SELECT batch_id FROM analytics._scope",
    "SELECT business FROM v_gl",
    "SELECT business FROM public.v_gl",
    "SELECT business FROM other_db.analytics.v_gl",
    "SELECT id FROM app.messages",
    "SELECT id FROM app.personas",
    "SELECT id FROM ops.batches",
    "SELECT sql_query FROM ops.queries",
    "SELECT model FROM semantic.models",
    "SELECT rolname FROM pg_catalog.pg_roles",
    "SELECT rolname FROM pg_roles",
    "SELECT usename FROM pg_user",
    "SELECT table_name FROM information_schema.tables",
    "SELECT n FROM generate_series(1, 10) AS n",
    "SELECT business FROM analytics.v_gl UNION SELECT entity_code FROM analytics.dim_entity",
    "SELECT business FROM (SELECT business FROM analytics.fact_gl_entry) AS raw",
    "WITH raw AS (SELECT entity_code FROM analytics.fact_gl_entry) SELECT entity_code FROM raw",
    "WITH v_gl AS (SELECT entity_code AS business FROM analytics.fact_gl_entry) "
    "SELECT business FROM v_gl",
    "SELECT business FROM analytics.v_gl WHERE entity IN "
    "(SELECT entity_code FROM analytics.dim_entity)",
], ids=lambda s: s[:40])
def test_only_the_approved_views_can_be_read(model, sql):
    assert refused(model, sql).code == "unsafe_sql"


@pytest.mark.parametrize("sql", [
    "SELECT pg_sleep(5) AS waited FROM analytics.v_gl",
    "SELECT business FROM analytics.v_gl WHERE pg_sleep(5) IS NOT NULL",
    "SELECT set_config('syncra.allowed_businesses', '*', true) AS widened FROM analytics.v_gl",
    "WITH s AS (SELECT set_config('syncra.batch_id', '', true) AS x FROM analytics.v_gl) "
    "SELECT x FROM s",
    "SELECT current_setting('syncra.allowed_businesses') AS scope FROM analytics.v_gl",
    "SELECT business FROM analytics.v_gl "
    "WHERE business = current_setting('syncra.business', true)",
    "SELECT pg_read_file('/etc/passwd') AS secret FROM analytics.v_gl",
    "SELECT business, dblink('x', 'y') AS remote FROM analytics.v_gl",
    "SELECT business, SUM(revenue_aed) AS revenue_aed FROM analytics.v_gl GROUP BY ROLLUP(business)",
    "SELECT business, SUM(revenue_aed) AS revenue_aed FROM analytics.v_gl GROUP BY CUBE(business)",
], ids=lambda s: s[:40])
def test_unapproved_functions_and_grouping_sets_are_refused(model, sql):
    assert refused(model, sql).code == "unsafe_sql"


def test_reserved_parameter_names_are_refused(model):
    sql = "SELECT business FROM analytics.v_gl WHERE business = :b"
    assert refused(model, sql, {"_syncra_limit": 1, "b": "Hospitality"}).code == "unsafe_sql"
    # Regression: the reserved name was refused as a parameter key but not in the SQL text.
    assert refused(model, "SELECT business FROM analytics.v_gl "
                          "WHERE entry_id < :_syncra_limit").code == "unsafe_sql"


def test_overlong_and_unparseable_sql_is_refused(model):
    assert refused(model, "SELECT business FROM analytics.v_gl WHERE " + " OR ".join(
        ["business = 'x'"] * 900)).code == "unsafe_sql"
    assert refused(model, "SELEKT business FROM analytics.v_gl").code == "unsafe_sql"


def test_user_values_are_bound_not_spliced(model):
    sql = "SELECT business, SUM(open_aed) AS open_aed FROM analytics.v_receivables " \
          "WHERE business = :business GROUP BY business"
    assert validate_sql(sql, {"business": "'; DROP TABLE app.messages; --"}, model=model) == sql


# ------------------------------------------------------------ the database boundary

HOSPITALITY = {"allowed_businesses": "Hospitality", "allowed_projects": "*"}
TREPPAN_TOWER = {"allowed_businesses": "Development", "allowed_projects": "TRT"}
FULL = {"allowed_businesses": "*", "allowed_projects": "*"}


def run(pub, sql, parameters=None, scope=None, filters=None):
    from app.query import execute_query

    return execute_query(sql, parameters or {}, pub, filters, scope=scope)["rows"]


@pytest.mark.parametrize("view,measure", [
    ("v_gl", "revenue_aed"), ("v_receivables", "open_aed"), ("v_payables", "open_aed"),
    ("v_cash_movements", "amount_aed"), ("v_bank_position", "balance_aed"),
    ("v_vat", "net_vat_aed"), ("v_period_close", "open_periods"),
])
def test_a_restricted_scope_never_returns_another_business(loads, view, measure):
    pub = loads[-1]
    every = run(pub, f"SELECT DISTINCT business FROM analytics.{view}", scope=FULL)
    assert len({r["business"] for r in every}) > 1
    seen = run(pub, f"SELECT DISTINCT business FROM analytics.{view}", scope=HOSPITALITY)
    assert {r["business"] for r in seen} <= {"Hospitality"}
    for sql, parameters in [
        (f"SELECT business, SUM({measure}) AS total FROM analytics.{view} "
         "WHERE business = :b GROUP BY business", {"b": "Development"}),
        (f"SELECT business, SUM({measure}) AS total FROM analytics.{view} "
         "WHERE business IN ('Development', 'Trading') OR 1 = 1 GROUP BY business", {}),
        (f"WITH everything AS (SELECT business, {measure} AS amount FROM analytics.{view}) "
         "SELECT business, SUM(amount) AS total FROM everything GROUP BY business", {}),
    ]:
        rows = run(pub, sql, parameters, scope=HOSPITALITY)
        assert {r["business"] for r in rows} <= {"Hospitality"}, sql
    # A page filter for another business narrows the scope; it never widens it.
    widened = run(pub, f"SELECT DISTINCT business FROM analytics.{view}", scope=HOSPITALITY,
                  filters={"business": "Development"})
    assert widened == []


def test_a_persona_is_held_to_its_businesses(loads):
    from app.identity import _current, clear_cache, set_user

    clear_cache()
    token = set_user("hospitality_head")
    try:
        rows = run(loads[-1], "SELECT business, COUNT(*) AS lines FROM analytics.v_gl "
                              "WHERE business <> :b GROUP BY business", {"b": "Hospitality"})
    finally:
        _current.reset(token)
    assert rows == []


def test_a_project_scope_sees_only_its_project(loads):
    pub = loads[-1]
    for view in ("v_gl", "v_receivables", "v_cash_movements", "v_collections"):
        rows = run(pub, f"SELECT DISTINCT project FROM analytics.{view} "
                        "WHERE project IS NULL OR project <> :p OR project = :p", {"p": "TRT"},
                   scope=TREPPAN_TOWER)
        assert {r["project"] for r in rows} == {"TRT"}, view


@pytest.mark.parametrize("table", [
    "analytics.fact_gl_entry", "analytics.fact_bank_txn", "analytics.dim_entity",
    "analytics._entities", "ops.batches", "ops.queries", "ops.control_results",
    "app.personas", "app.messages", "app.tasks", "semantic.models",
])
def test_the_reader_role_cannot_read_outside_the_views(database, table):
    from app.db import engine

    with engine("reader").connect() as conn:
        with pytest.raises(DBAPIError) as error:
            conn.execute(text(f"SELECT 1 FROM {table} LIMIT 1"))
    assert "permission denied" in str(error.value).lower()


def test_the_reader_role_sees_nothing_without_a_scope(database):
    from app.db import engine

    with engine("reader").connect() as conn:
        assert conn.execute(text("SELECT COUNT(*) FROM analytics.v_gl")).scalar_one() == 0
        conn.execute(text("SELECT set_config('syncra.allowed_businesses', '*', true)"))
        # A scope with no load still returns nothing.
        assert conn.execute(text("SELECT COUNT(*) FROM analytics.v_gl")).scalar_one() == 0
