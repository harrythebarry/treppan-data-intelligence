"""Data lenses: a run of each lens on each load, every signal it evaluated, and the findings
it carries from one load to the next with their events. See docs/DATA_LENSES.md.

A finding is keyed by its fingerprint (lens, check, slice, window) for its whole life: it
opens, is seen again, escalates, resolves, and may be dismissed or reopened on the same row.
A task raised from a finding keeps a link to it, so the task's verification tells whether
the action worked.
"""

from alembic import op

revision = "013"
down_revision = "012"


def upgrade():
    op.execute("""
        CREATE TABLE ops.lens_runs (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            lens_id text NOT NULL,
            lens_version text NOT NULL,
            publication_id uuid NOT NULL REFERENCES ops.publications,
            as_of date NOT NULL,
            job_id uuid,
            status text NOT NULL CHECK(status IN ('running','succeeded','failed')),
            historical boolean NOT NULL DEFAULT false,
            trust jsonb NOT NULL DEFAULT '{}',
            stats jsonb NOT NULL DEFAULT '{}',
            error text,
            started_at timestamptz NOT NULL DEFAULT now(),
            finished_at timestamptz,
            UNIQUE(lens_id, publication_id)
        );
        CREATE INDEX ON ops.lens_runs(lens_id, as_of DESC);
        CREATE TABLE ops.lens_signals (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            run_id uuid NOT NULL REFERENCES ops.lens_runs ON DELETE CASCADE,
            fingerprint text NOT NULL,
            check_id text NOT NULL,
            slice jsonb NOT NULL,
            window_key text,
            fired boolean NOT NULL,
            kept boolean NOT NULL DEFAULT false,
            severity text,
            impact_aed numeric,
            value numeric,
            previous numeric,
            trust jsonb NOT NULL DEFAULT '{}',
            reason text
        );
        CREATE INDEX ON ops.lens_signals(fingerprint, run_id);
        CREATE INDEX ON ops.lens_signals(run_id);
        CREATE TABLE app.findings (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            fingerprint text NOT NULL UNIQUE,
            lens_id text NOT NULL,
            check_id text NOT NULL,
            polarity text NOT NULL CHECK(polarity IN ('risk','opportunity','trust')),
            severity text NOT NULL CHECK(severity IN ('high','watch','info')),
            status text NOT NULL
                CHECK(status IN ('open','acknowledged','dismissed','resolved')),
            escalated boolean NOT NULL DEFAULT false,
            slice jsonb NOT NULL,
            window_key text,
            window_label text,
            measures text[] NOT NULL,
            impact_aed numeric NOT NULL,
            value numeric,
            previous numeric,
            unit text,
            headline text NOT NULL,
            narrative jsonb,
            evidence jsonb NOT NULL,
            trust jsonb NOT NULL,
            owner text NOT NULL,
            score numeric NOT NULL DEFAULT 0,
            surfaced_publication_id uuid REFERENCES ops.publications,
            first_publication_id uuid NOT NULL REFERENCES ops.publications,
            last_publication_id uuid NOT NULL REFERENCES ops.publications,
            resolved_publication_id uuid REFERENCES ops.publications,
            seen_count integer NOT NULL DEFAULT 1,
            dismissed_reason text CHECK(dismissed_reason IN
                ('expected','seasonal','known_event','definition_issue','not_material','other')),
            dismissed_impact_aed numeric,
            dismissed_note text,
            created_at timestamptz NOT NULL DEFAULT now(),
            updated_at timestamptz NOT NULL DEFAULT now()
        );
        CREATE INDEX ON app.findings(status, lens_id);
        CREATE INDEX ON app.findings(surfaced_publication_id);
        CREATE TABLE app.finding_events (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            finding_id uuid NOT NULL REFERENCES app.findings ON DELETE CASCADE,
            publication_id uuid REFERENCES ops.publications,
            kind text NOT NULL CHECK(kind IN ('opened','seen','escalated','resolved','reopened',
                'acknowledged','dismissed','task_created')),
            actor text NOT NULL,
            detail jsonb NOT NULL DEFAULT '{}',
            created_at timestamptz NOT NULL DEFAULT now()
        );
        CREATE INDEX ON app.finding_events(finding_id, id);
        ALTER TABLE app.tasks ADD COLUMN finding_id uuid REFERENCES app.findings
            ON DELETE SET NULL;

        GRANT SELECT, INSERT, UPDATE, DELETE ON ops.lens_runs, ops.lens_signals, app.findings,
            app.finding_events TO syncra_app;
    """)


def downgrade():
    raise RuntimeError("Destructive downgrade is disabled. Restore an approved backup instead.")
