"""The data-integration portal: connections to source systems, their runs, and the persona
that administers them.

A connection keeps its settings in plain JSON and its passwords and keys encrypted with the
key in INTEGRATION_SECRET_KEY; the database never holds a secret in clear. A run is a test or
a sync, started by a person or by the schedule.
"""

from alembic import op

revision = "012"
down_revision = "011"


def upgrade():
    op.execute("""
        CREATE TABLE ops.connections (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            name text NOT NULL,
            connector text NOT NULL,
            settings jsonb NOT NULL DEFAULT '{}',
            secrets bytea,
            secret_fields jsonb NOT NULL DEFAULT '[]',
            datasets jsonb NOT NULL DEFAULT '[]',
            schedule text NOT NULL DEFAULT 'manual'
                CHECK(schedule IN ('manual','hourly','daily','weekly')),
            schedule_time text NOT NULL DEFAULT '06:00',
            enabled boolean NOT NULL DEFAULT true,
            status text NOT NULL DEFAULT 'new'
                CHECK(status IN ('new','ok','failed','unreachable','attention')),
            status_detail text,
            last_tested_at timestamptz,
            last_run_at timestamptz,
            next_run_at timestamptz,
            created_by text NOT NULL,
            created_at timestamptz NOT NULL DEFAULT now(),
            updated_at timestamptz NOT NULL DEFAULT now(),
            UNIQUE(name)
        );
        CREATE TABLE ops.connection_runs (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            connection_id uuid NOT NULL REFERENCES ops.connections ON DELETE CASCADE,
            kind text NOT NULL CHECK(kind IN ('test','sync')),
            trigger text NOT NULL CHECK(trigger IN ('manual','schedule')),
            status text NOT NULL CHECK(status IN ('running','succeeded','failed')),
            summary text,
            detail jsonb NOT NULL DEFAULT '{}',
            batch_ids jsonb NOT NULL DEFAULT '[]',
            job_id uuid,
            started_by text NOT NULL,
            started_at timestamptz NOT NULL DEFAULT now(),
            finished_at timestamptz
        );
        CREATE INDEX ON ops.connection_runs(connection_id, started_at DESC);

        INSERT INTO app.personas(id,name,title,department,businesses,projects,sort_order)
        VALUES ('data_admin','Data Administrator','Finance systems administrator',
                'Finance systems',NULL,NULL,99)
        ON CONFLICT(id) DO NOTHING;

        GRANT SELECT, INSERT, UPDATE, DELETE ON ops.connections, ops.connection_runs
            TO syncra_app;
    """)


def downgrade():
    raise RuntimeError("Destructive downgrade is disabled. Restore an approved backup instead.")
