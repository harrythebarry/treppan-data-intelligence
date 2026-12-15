"""Allow exports to pin a report revision, brief revision or dashboard snapshot."""

from alembic import op

revision = "004"
down_revision = "003"


def upgrade():
    op.execute("""
        ALTER TABLE app.exports ALTER COLUMN report_revision_id DROP NOT NULL;
        ALTER TABLE app.exports ADD brief_id uuid REFERENCES app.briefs;
        ALTER TABLE app.exports ADD dashboard_spec jsonb;
        ALTER TABLE app.exports ADD CONSTRAINT export_has_one_source
            CHECK (num_nonnulls(report_revision_id, brief_id, dashboard_spec) = 1);
    """)


def downgrade():
    raise RuntimeError("Retain exported brief/dashboard evidence; restore a backup to downgrade.")
