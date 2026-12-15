"""Invalidate browser history references after an explicit local workspace reset."""

from alembic import op

revision = "005"
down_revision = "004"


def upgrade():
    op.execute("""
        CREATE TABLE ops.workspace_state (
            singleton boolean PRIMARY KEY DEFAULT true CHECK(singleton),
            epoch uuid NOT NULL DEFAULT gen_random_uuid()
        );
        INSERT INTO ops.workspace_state(singleton) VALUES(true);
        GRANT SELECT ON ops.workspace_state TO syncra_app;
    """)


def downgrade():
    op.execute("DROP TABLE ops.workspace_state")
