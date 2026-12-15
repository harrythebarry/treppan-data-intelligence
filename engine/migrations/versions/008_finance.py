"""Replace the orders domain with the finance star schema and its scoped views."""

from pathlib import Path

from alembic import op

revision = "008"
down_revision = "007"


def upgrade():
    op.execute("""
        DROP VIEW IF EXISTS analytics.v_procurement_process, analytics.v_order_directory,
            analytics.v_orders, analytics._orders_scoped;
        DROP TABLE IF EXISTS analytics.procurement_process_snapshot, analytics.order_snapshot,
            raw.order_details, raw.order_status_summary, raw.column_dictionary,
            ops.source_comparisons;
        TRUNCATE semantic.context_embeddings, semantic.entity_aliases,
            semantic.metric_definitions, semantic.catalog_entries;
        ALTER TABLE ops.batches ADD COLUMN as_of date, ADD COLUMN label text;
    """)
    op.get_bind().exec_driver_sql((Path(__file__).parents[1] / "finance.sql").read_text())


def downgrade():
    raise RuntimeError("Destructive downgrade is disabled. Restore an approved backup instead.")
