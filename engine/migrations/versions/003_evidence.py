"""Pin dictionaries and preserve inspectable source comparisons."""

from alembic import op

revision = "003"
down_revision = "002"


def upgrade():
    op.execute("""
        CREATE TABLE raw.column_dictionary (
            batch_id uuid NOT NULL REFERENCES ops.batches,
            row_number integer NOT NULL, payload jsonb NOT NULL,
            PRIMARY KEY(batch_id,row_number)
        );
        CREATE TABLE ops.source_comparisons (
            batch_id uuid NOT NULL REFERENCES ops.batches,
            order_code text NOT NULL, field text NOT NULL,
            detail_values jsonb NOT NULL, summary_values jsonb NOT NULL,
            source_references jsonb NOT NULL,
            interpretation text NOT NULL DEFAULT 'Business interpretation pending',
            PRIMARY KEY(batch_id,order_code,field)
        );
        ALTER TABLE semantic.catalog_entries ADD review_status text NOT NULL
            DEFAULT 'technically_verified';
        UPDATE semantic.catalog_entries SET review_status='business_confirmation_pending'
            WHERE origin='client_dictionary';
        GRANT SELECT ON ops.source_comparisons TO syncra_app;
    """)


def downgrade():
    raise RuntimeError("Restore an approved backup instead.")
