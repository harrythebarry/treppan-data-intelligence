"""The `figures_access` module: roles against domains, mappings of Brain's organisation to the
data, the people the engine has seen sign in, and the stored widget library.

- di.role_grants: one row per role: its reach, a level per domain and its parts. Every change
  is audited with a reason (app/modules/access).
- di.mappings: a Brain company, department or project to a data business and, optionally,
  project codes. Anything unmapped is visible only at the group.
- di.access_people: who has signed in, with the positions Brain last gave (ids only), so Admin
  can list who holds a role. Brain stays the source of who people are.
- di.figures_widgets: the widget library seeded from the standard views (app/modules/figures).
- computed_reads on the stored results of migration 014: the domains each was computed from, with
  the rows read of each, beside the scope it was computed under. A question is stored before it
  is answered, so writing the answer stamps it again. A job's result is stamped the same way.

Rows are seeded by the modules on first use (an empty table is seeded), so a test database,
whose `di` tables are emptied between tests, behaves like a fresh install.
"""

from alembic import op

from app.platform.lifecycle import LIFECYCLE_COLUMNS

STORED_RESULTS = ("ops.queries", "app.messages", "app.briefs", "app.insights", "app.exports",
                  "app.report_revisions")

revision = "015"
down_revision = "014"


def upgrade():
    op.execute(f"""
        CREATE TABLE di.role_grants (
            id text PRIMARY KEY CHECK (id ~ '^[a-z][a-z0-9_]{{1,39}}$'),
            name text NOT NULL,
            reach text NOT NULL CHECK (reach IN ('group','company','department','projects')),
            levels jsonb NOT NULL,
            parts jsonb NOT NULL DEFAULT '[]',
            preset text,
            {LIFECYCLE_COLUMNS}
        );

        CREATE TABLE di.mappings (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            kind text NOT NULL CHECK (kind IN ('company','department','project')),
            brain_id text NOT NULL,
            business text NOT NULL,
            projects jsonb,
            {LIFECYCLE_COLUMNS}
        );
        CREATE UNIQUE INDEX mappings_live ON di.mappings(kind, brain_id, business)
            WHERE deleted_at IS NULL;

        CREATE TABLE di.access_people (
            id text PRIMARY KEY,
            name text NOT NULL DEFAULT '',
            title text NOT NULL DEFAULT '',
            positions jsonb NOT NULL DEFAULT '[]',
            perms jsonb NOT NULL DEFAULT '[]',
            first_seen timestamptz NOT NULL DEFAULT now(),
            last_seen timestamptz NOT NULL DEFAULT now()
        );

        CREATE TABLE di.figures_widgets (
            id text PRIMARY KEY,
            type text NOT NULL CHECK (type IN ('kpi','bar','line','columns','table','list','checklist')),
            title text NOT NULL,
            kpi text NOT NULL,
            domain text NOT NULL,
            route text NOT NULL CHECK (route IN ('certified','composed','exploratory')),
            request jsonb NOT NULL,
            spec jsonb NOT NULL,
            source text NOT NULL,
            wide boolean NOT NULL DEFAULT false,
            sort_order integer NOT NULL DEFAULT 0,
            {LIFECYCLE_COLUMNS}
        );
        CREATE INDEX ON di.figures_widgets(sort_order) WHERE deleted_at IS NULL;
    """)
    record_reads()


def record_reads():
    """computed_reads beside computed_scope, and the triggers that fill it."""
    op.execute("""
        CREATE FUNCTION di.stamp_reads() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF TG_OP = 'UPDATE' THEN
                NEW.computed_scope := NULLIF(current_setting('syncra.actor_scope', true), '');
                NEW.computed_reads := NULLIF(current_setting('syncra.actor_reads', true), '')::jsonb;
            ELSIF NEW.computed_reads IS NULL THEN
                NEW.computed_reads := NULLIF(current_setting('syncra.actor_reads', true), '')::jsonb;
            END IF;
            RETURN NEW;
        END $$;
    """)
    for table in STORED_RESULTS:
        name = table.replace(".", "_")
        op.execute(f"""
            ALTER TABLE {table} ADD COLUMN computed_reads jsonb;
            CREATE TRIGGER {name}_stamp_reads BEFORE INSERT ON {table}
                FOR EACH ROW EXECUTE FUNCTION di.stamp_reads();
        """)
    op.execute("""
        ALTER TABLE ops.jobs ADD COLUMN computed_scope text, ADD COLUMN computed_reads jsonb;
        CREATE TRIGGER ops_jobs_stamp_result BEFORE UPDATE OF result ON ops.jobs
            FOR EACH ROW EXECUTE FUNCTION di.stamp_reads();
        CREATE TRIGGER app_messages_stamp_answer BEFORE UPDATE OF response ON app.messages
            FOR EACH ROW EXECUTE FUNCTION di.stamp_reads();
    """)


def downgrade():
    raise RuntimeError("Destructive downgrade is disabled. Restore an approved backup instead.")
