"""Initial analytical, semantic, application and operational storage."""

from pathlib import Path

from alembic import op
from psycopg import sql

from app.config import settings

revision = "001"
down_revision = None


def upgrade():
    connection = op.get_bind()
    connection.exec_driver_sql((Path(__file__).parents[1] / "schema.sql").read_text())
    cfg = settings()
    raw = connection.connection.driver_connection
    for role, password in [
        ("syncra_app", cfg.app_db_password.get_secret_value()),
        ("syncra_reader", cfg.reader_db_password.get_secret_value()),
    ]:
        if not raw.execute("SELECT 1 FROM pg_roles WHERE rolname=%s", (role,)).fetchone():
            raw.execute(
                sql.SQL("CREATE ROLE {} LOGIN PASSWORD {}").format(
                    sql.Identifier(role), sql.Literal(password)
                )
            )
    database = raw.execute("SELECT current_database()").fetchone()[0]
    raw.execute(
        sql.SQL("GRANT CONNECT ON DATABASE {} TO syncra_app, syncra_reader").format(
            sql.Identifier(database)
        )
    )
    connection.exec_driver_sql("""
        GRANT USAGE ON SCHEMA app, ops, semantic TO syncra_app;
        GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA app, ops TO syncra_app;
        GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA app, ops TO syncra_app;
        GRANT SELECT ON ALL TABLES IN SCHEMA semantic TO syncra_app;
        GRANT USAGE ON SCHEMA analytics TO syncra_reader;
        GRANT SELECT ON analytics.v_orders, analytics.v_order_directory,
                        analytics.v_procurement_process TO syncra_reader;
        ALTER ROLE syncra_reader SET default_transaction_read_only=on;
        ALTER ROLE syncra_reader SET statement_timeout='10s';
    """)


def downgrade():
    raise RuntimeError("Destructive downgrade is disabled. Restore an approved backup instead.")
