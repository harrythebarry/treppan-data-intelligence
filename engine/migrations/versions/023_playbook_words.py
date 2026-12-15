"""The "Reach a target" playbook says the rule the product follows: a done task needs one load since it was raised."""

from alembic import op

revision = "023"
down_revision = "022"

BEFORE = "The tracked figure reaches its target on two loads that agree."
AFTER = "The task is marked done, and a load since it was raised shows its figure at the target."


def _say(words: str, held: str) -> None:
    # Words somebody has edited since are theirs.
    op.execute(f"UPDATE di.evidence_playbooks SET what = '{words}' WHERE id = 'pb-target' AND what = '{held}'")


def upgrade():
    _say(AFTER, BEFORE)


def downgrade():
    _say(BEFORE, AFTER)
