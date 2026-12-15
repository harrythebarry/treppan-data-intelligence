"""Avoid casting empty optional date settings, regardless of predicate evaluation order."""

from pathlib import Path

from alembic import op

revision = "002"
down_revision = "001"


def upgrade():
    script = (Path(__file__).parents[1] / "schema.sql").read_text()
    statement = script.split("CREATE VIEW analytics._orders_scoped AS", 1)[1].split(
        "CREATE VIEW analytics.v_orders AS", 1
    )[0]
    op.get_bind().exec_driver_sql("CREATE OR REPLACE VIEW analytics._orders_scoped AS" + statement)


def downgrade():
    raise RuntimeError("Restore an approved backup instead.")
