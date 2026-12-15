"""People, saved dashboards, pins, tasks tracked to a KPI, rooms, controls and Watch."""

from alembic import op

revision = "009"
down_revision = "008"


def upgrade():
    op.execute("""
        CREATE TABLE semantic.models (
            semantic_version text PRIMARY KEY, model jsonb NOT NULL,
            created_at timestamptz NOT NULL DEFAULT now()
        );
        CREATE TABLE ops.control_results (
            batch_id uuid NOT NULL REFERENCES ops.batches, control_id text NOT NULL,
            label text NOT NULL, source_report text NOT NULL,
            expected_aed numeric(18,2), actual_aed numeric(18,2), difference_aed numeric(18,2),
            status text NOT NULL CHECK(status IN ('pass','fail')),
            measures jsonb NOT NULL DEFAULT '[]', detail text,
            PRIMARY KEY(batch_id, control_id)
        );
        CREATE TABLE ops.watch_items (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            batch_id uuid NOT NULL REFERENCES ops.batches, kind text NOT NULL,
            subject text NOT NULL, detail text NOT NULL, measures jsonb NOT NULL DEFAULT '[]',
            status text NOT NULL DEFAULT 'open' CHECK(status IN ('open','explained')),
            created_at timestamptz NOT NULL DEFAULT now()
        );

        CREATE TABLE app.personas (
            id text PRIMARY KEY, name text NOT NULL, title text NOT NULL,
            department text NOT NULL, businesses jsonb, projects jsonb,
            sort_order integer NOT NULL DEFAULT 0
        );

        CREATE TABLE app.dashboards (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(), user_id text NOT NULL,
            title text NOT NULL, template_id text, saved boolean NOT NULL DEFAULT false,
            is_template boolean NOT NULL DEFAULT false,
            created_at timestamptz NOT NULL DEFAULT now(),
            updated_at timestamptz NOT NULL DEFAULT now()
        );
        CREATE TABLE app.dashboard_revisions (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            dashboard_id uuid NOT NULL REFERENCES app.dashboards ON DELETE CASCADE,
            revision integer NOT NULL, publication_id uuid NOT NULL REFERENCES ops.publications,
            instruction text NOT NULL, spec jsonb NOT NULL, notes jsonb NOT NULL DEFAULT '[]',
            filters jsonb NOT NULL DEFAULT '{}',
            created_at timestamptz NOT NULL DEFAULT now(), UNIQUE(dashboard_id, revision)
        );

        CREATE TABLE app.pins (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(), user_id text NOT NULL,
            page text NOT NULL DEFAULT 'My dashboard', title text NOT NULL,
            kind text NOT NULL CHECK(kind IN ('tile','chart')), element jsonb NOT NULL,
            filters jsonb NOT NULL DEFAULT '{}', source jsonb NOT NULL DEFAULT '{}',
            position integer NOT NULL DEFAULT 0, alert jsonb,
            created_at timestamptz NOT NULL DEFAULT now()
        );
        CREATE INDEX ON app.pins(user_id, page, position);

        CREATE TABLE app.rooms (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(), title text NOT NULL,
            created_by text NOT NULL, element jsonb NOT NULL,
            filters jsonb NOT NULL DEFAULT '{}',
            publication_id uuid NOT NULL REFERENCES ops.publications,
            created_at timestamptz NOT NULL DEFAULT now()
        );
        CREATE TABLE app.room_members (
            room_id uuid NOT NULL REFERENCES app.rooms ON DELETE CASCADE,
            user_id text NOT NULL, PRIMARY KEY(room_id, user_id)
        );

        CREATE TABLE app.tasks (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(), created_by text NOT NULL,
            title text NOT NULL, note text NOT NULL DEFAULT '',
            measure_id text NOT NULL, request jsonb NOT NULL,
            baseline_value numeric, baseline_publication_id uuid REFERENCES ops.publications,
            baseline_as_of date,
            target_op text NOT NULL CHECK(target_op IN ('gte','lte')),
            target_value numeric NOT NULL,
            current_value numeric, current_as_of date,
            owner_id text NOT NULL, watchers jsonb NOT NULL DEFAULT '[]', due_date date,
            work_status text NOT NULL DEFAULT 'open'
                CHECK(work_status IN ('open','in_progress','done','cancelled')),
            target_met boolean NOT NULL DEFAULT false,
            closed_publication_id uuid REFERENCES ops.publications, closed_at timestamptz,
            cancel_reason text, source jsonb NOT NULL DEFAULT '{}',
            room_id uuid REFERENCES app.rooms ON DELETE SET NULL,
            created_at timestamptz NOT NULL DEFAULT now(),
            updated_at timestamptz NOT NULL DEFAULT now()
        );
        CREATE TABLE app.task_events (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            task_id uuid NOT NULL REFERENCES app.tasks ON DELETE CASCADE,
            actor text NOT NULL, kind text NOT NULL, detail jsonb NOT NULL DEFAULT '{}',
            created_at timestamptz NOT NULL DEFAULT now()
        );

        CREATE TABLE app.room_messages (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            room_id uuid NOT NULL REFERENCES app.rooms ON DELETE CASCADE,
            author_id text NOT NULL,
            kind text NOT NULL CHECK(kind IN ('comment','evidence','decision')),
            body text NOT NULL, evidence jsonb, anchor jsonb, pin_number integer,
            task_id uuid REFERENCES app.tasks ON DELETE SET NULL,
            created_at timestamptz NOT NULL DEFAULT now()
        );
        CREATE INDEX ON app.room_messages(room_id, id);

        ALTER TABLE app.conversations ADD COLUMN room_id uuid
            REFERENCES app.rooms ON DELETE CASCADE;
        ALTER TABLE app.conversations DROP CONSTRAINT conversations_assistant_type_check;
        ALTER TABLE app.conversations ADD CONSTRAINT conversations_assistant_type_check
            CHECK(assistant_type IN ('analytics','reports','dashboards'));
        ALTER TABLE app.dashboards ADD COLUMN conversation_id uuid REFERENCES app.conversations;

        GRANT SELECT ON semantic.models TO syncra_app;
        GRANT SELECT, INSERT, UPDATE, DELETE ON ops.control_results, ops.watch_items,
            app.personas, app.dashboards, app.dashboard_revisions, app.pins, app.rooms,
            app.room_members, app.tasks, app.task_events, app.room_messages TO syncra_app;
        GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA app, ops TO syncra_app;
    """)


def downgrade():
    raise RuntimeError("Destructive downgrade is disabled. Restore an approved backup instead.")
