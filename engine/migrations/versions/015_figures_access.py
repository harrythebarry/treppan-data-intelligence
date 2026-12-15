"""Reserved for the `figures_access` module: its tables in the `di` schema, prefixed by the module.

Created empty by the kernel so the chain is fixed. Only the module named here fills it. Tables
a person can change carry the lifecycle columns (app.platform.lifecycle.LIFECYCLE_COLUMNS).
"""

revision = "015"
down_revision = "014"


def upgrade():
    pass


def downgrade():
    raise RuntimeError("Destructive downgrade is disabled. Restore an approved backup instead.")
