"""Index durable progress/answer replay by job and event cursor."""

from alembic import op

revision = "006"
down_revision = "005"


def upgrade():
    op.execute("CREATE INDEX job_events_job_cursor ON ops.job_events(job_id,id)")


def downgrade():
    op.execute("DROP INDEX ops.job_events_job_cursor")
