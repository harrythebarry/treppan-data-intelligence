"""Data admin and sources: KPI sign-offs. Everything else the module keeps (roles, mappings, the
audit, deleted objects, connections, loads) belongs to the kernel, the access module or the
engine's `ops` schema."""

revision = "021"
down_revision = "020"


def upgrade():
    from alembic import op

    op.execute("""
        CREATE TABLE di.admin_kpi_signoffs (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            kpi text NOT NULL,
            load_id text NOT NULL,
            reason text NOT NULL,
            signed_by text NOT NULL,
            signed_at timestamptz NOT NULL DEFAULT now(),
            withdrawn_by text,
            withdrawn_at timestamptz
        );
        -- one live sign-off per KPI; a withdrawn one stays as a record
        CREATE UNIQUE INDEX admin_kpi_signoffs_live ON di.admin_kpi_signoffs(kpi)
            WHERE withdrawn_at IS NULL;
    """)


def downgrade():
    raise RuntimeError("Destructive downgrade is disabled. Restore an approved backup instead.")
