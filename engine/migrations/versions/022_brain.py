"""Reserved for the `brain` module: its tables in the `di` schema, prefixed by the module.

Created empty by the kernel so the chain is fixed. Only the module named here fills it. Tables
a person can change carry the lifecycle columns (app.platform.lifecycle.LIFECYCLE_COLUMNS).
"""

revision = "022"
down_revision = "021"


def upgrade():
    pass


def downgrade():
    raise RuntimeError("Destructive downgrade is disabled. Restore an approved backup instead.")
