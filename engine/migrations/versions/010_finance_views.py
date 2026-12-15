"""Recreate the scoped finance views from migrations/finance.sql.

Rows with no project (VAT returns, period close) follow the project scope; cash month-ends and
unreconciled lines carry the project name; an instalment is one row however many invoices it has.
"""

from pathlib import Path

from alembic import op

revision = "010"
down_revision = "009"
MARKER = "-- Scope: the load"


def upgrade():
    sql = (Path(__file__).parents[1] / "finance.sql").read_text()
    views = sql[sql.index(MARKER):]
    op.execute("""
        DROP FUNCTION IF EXISTS analytics.project_ok(text) CASCADE;
        DROP VIEW IF EXISTS analytics._scope CASCADE;
    """)
    op.get_bind().exec_driver_sql(views)


def downgrade():
    raise RuntimeError("Destructive downgrade is disabled. Restore an approved backup instead.")
