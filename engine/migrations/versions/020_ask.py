"""Reserved for the `ask` module: its tables in the `di` schema, prefixed by the module.

Created empty by the kernel so the chain is fixed. Only the module named here fills it. Tables
a person can change carry the lifecycle columns (app.platform.lifecycle.LIFECYCLE_COLUMNS).
"""

revision = "020"
down_revision = "019"


def upgrade():
    pass


def downgrade():
    raise RuntimeError("Destructive downgrade is disabled. Restore an approved backup instead.")
