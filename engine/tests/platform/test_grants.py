"""Scope grants in the database views (docs/ARCHITECTURE.md section 4): a row is visible when any
grant covers it; a grant is all of a business or named projects of it; no grants, no rows."""

import pytest
from sqlalchemy import text

from app.db import analytics_connection
from app.platform.actor import ScopeGrant

VIEWS_WITH_PROJECTS = ("v_cash_movements", "v_receivables", "v_payables", "v_gl", "v_sales",
                       "v_projects", "v_bank_position")
UNPROJECTED = ("v_vat", "v_period_close")


@pytest.fixture(scope="module")
def pub(database):
    from app.db import publications

    return publications()[-1]


def rows(pub, view, scope, columns="business, project"):
    with analytics_connection(pub, scope=scope) as conn:
        return [tuple(r) for r in conn.execute(text(f"SELECT {columns} FROM analytics.{view}"))]


@pytest.fixture(scope="module")
def choice(pub):
    """Business A whole, and one project of a different business B."""
    every = rows(pub, "v_projects", "*")
    b = next(x for x in sorted({y for y, _ in every}) if sum(1 for y, _ in every if y == x) > 1)
    project = sorted(p for x, p in every if x == b)[0]
    a = sorted({x for (x,) in rows(pub, "v_entities", "*", "business")} - {b})[0]
    return a, b, project


def test_all_of_one_business_and_one_project_of_another_is_exactly_those_rows(pub, choice):
    a, b, project = choice
    grants = (ScopeGrant(a, None), ScopeGrant(b, (project,)))
    for view in VIEWS_WITH_PROJECTS:
        everything = rows(pub, view, "*")
        want = sorted(r for r in everything if r[0] == a or (r[0] == b and r[1] == project))
        got = sorted(rows(pub, view, grants))
        assert got == want, view
        assert any(r[0] == b for r in got), view
        assert len({r[1] for r in got if r[0] == b}) == 1, view
    for view in UNPROJECTED:
        everything = rows(pub, view, "*", "business")
        got = rows(pub, view, grants, "business")
        # Rows with no project need the whole business: B's are not visible.
        assert sorted(got) == sorted(r for r in everything if r[0] == a), view
        assert got, view


def test_no_grants_returns_no_rows(pub):
    for view in VIEWS_WITH_PROJECTS + UNPROJECTED + ("v_entities",):
        assert rows(pub, view, (), "business") == [], view


def test_the_legacy_scope_dict_still_reads_the_same_rows(pub, choice):
    a, b, project = choice
    legacy = {"allowed_businesses": b, "allowed_projects": project}
    assert sorted(rows(pub, "v_receivables", legacy)) == sorted(
        rows(pub, "v_receivables", (ScopeGrant(b, (project,)),)))
    assert rows(pub, "v_receivables", {"allowed_businesses": "*", "allowed_projects": "*"}) \
        == rows(pub, "v_receivables", "*")


def test_a_project_filter_cannot_widen_a_grant(pub, choice):
    a, b, project = choice
    other = sorted({p for x, p in rows(pub, "v_projects", "*") if x == b and p != project})[0]
    with analytics_connection(pub, filters={"project": other},
                              scope=(ScopeGrant(b, (project,)),)) as conn:
        assert conn.execute(text("SELECT count(*) FROM analytics.v_receivables")).scalar() == 0


@pytest.mark.no_actor
def test_no_actor_means_no_access(pub):
    from app.platform.errors import DataError

    with pytest.raises(DataError):
        with analytics_connection(pub):
            pass
