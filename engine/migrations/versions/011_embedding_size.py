"""Let context vectors take the configured embedding model's size.

The column was vector(3072), the size of the hosted model. A local model is smaller
(mxbai-embed-large has 1,024). Each row's model_id names the model and its size, and retrieval
compares only rows of one model_id, so the column no longer fixes a size. There is no vector
index to rebuild: the catalogue is small enough to scan.
"""

from alembic import op

revision = "011"
down_revision = "010"


def upgrade():
    op.execute("ALTER TABLE semantic.context_embeddings ALTER COLUMN embedding TYPE vector")


def downgrade():
    raise RuntimeError("Destructive downgrade is disabled. Restore an approved backup instead.")
