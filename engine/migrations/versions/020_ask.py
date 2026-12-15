"""The `ask` module.

- di.ask_answers: one row per question answered: who asked, the finished card, and what it was computed from
  (`computed_scope`, `computed_reads`), so it is shown again only while its asker's access still covers it. An answer
  belongs to the person who asked; a room shows it only when they post it. Nobody changes an answer, so it carries no
  lifecycle columns. A question may hold a figure, so it stays in this row and is never audited or logged.
- di.ask_tiles: the board tiles made for answers the widget library has no tile for, so asking again makes no new one.

`id` is letters only: TAI and links keep it instead of the card, and what they keep holds no digit.
"""

from alembic import op

revision = "020"
down_revision = "019"


def upgrade():
    op.execute("""
        CREATE TABLE di.ask_answers (
            id text PRIMARY KEY CHECK (id ~ '^[a-z]{26}$'),
            asker text NOT NULL,
            key text NOT NULL,
            channel text NOT NULL CHECK (channel IN ('app','mcp')),
            question text NOT NULL,
            context jsonb NOT NULL DEFAULT '{}',
            status text NOT NULL CHECK (status IN ('working','answered','refused')),
            route text CHECK (route IN ('certified','composed','exploratory')),
            kpi text,
            slice text,
            card jsonb,
            problem jsonb,
            tracked boolean NOT NULL DEFAULT false,
            job_id uuid,
            publication_id uuid NOT NULL,
            computed_scope text,
            computed_reads jsonb,
            created_at timestamptz NOT NULL DEFAULT now(),
            finished_at timestamptz,
            UNIQUE (asker, key),
            CHECK (status <> 'answered' OR (card IS NOT NULL AND route IS NOT NULL AND computed_reads IS NOT NULL))
        );
        CREATE INDEX ask_answers_asker ON di.ask_answers (asker, created_at DESC);

        CREATE TABLE di.ask_tiles (
            kpi text NOT NULL,
            slice text NOT NULL,
            period text NOT NULL,
            made_by text NOT NULL,
            widget text NOT NULL,
            PRIMARY KEY (made_by, kpi, slice, period)
        );
    """)


def downgrade():
    raise RuntimeError("Destructive downgrade is disabled. Restore an approved backup instead.")
