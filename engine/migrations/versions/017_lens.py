"""The `lens` and `tasks` modules.

Data Lens. The engine's machinery keeps its own tables (ops.lens_runs, ops.lens_signals, app.findings); these sit
beside them:
- di.lens_lenses: every lens people see. `shipped` rows mirror context/lenses/*.yaml (their rule stays in code); `app`
  rows are made in the app and hold the whole definition.
- di.lens_signals: one row per thing a lens found, for shipped and app lenses alike: the app's state, its owner, how
  many loads it has been seen on, a snooze, and the first quiet load (a signal resolves only when two loads agree).
- di.lens_signal_events: what happened to a signal after it opened. di.lens_news: what there is to tell about it.
- di.lens_alerts, di.lens_watches (and what a watch has already seen), di.lens_subscriptions: each person's own.
- di.lens_loads: which load is the day's first, and whether its news went out. di.lens_told: every data item a person
  was told, by day: at most five.

Tasks (decision D7). The task lives in Brain:
- di.tasks_links: the link from a Brain task to a figure: the request, its value when raised, the target.
- di.tasks_checks: the figure read on each load, the verdict, and the fact sent to Brain.
"""

from alembic import op

from app.platform.lifecycle import LIFECYCLE_COLUMNS

revision = "017"
down_revision = "016"


def upgrade():
    op.execute(f"""
        CREATE TABLE di.lens_lenses (
            id text PRIMARY KEY DEFAULT 'lens-' || replace(gen_random_uuid()::text, '-', ''),
            origin text NOT NULL DEFAULT 'app' CHECK (origin IN ('app','shipped')),
            name text NOT NULL,
            objective text NOT NULL,
            kind text NOT NULL CHECK (kind IN ('plan','threshold','trend','reconciliation','restatement','quality',
                                               'opportunity')),
            kpi text NOT NULL,
            goal jsonb NOT NULL,
            watches jsonb NOT NULL,
            rule jsonb NOT NULL,
            slice text NOT NULL CHECK (slice IN ('project','company','counterparty','account')),
            audience jsonb NOT NULL,
            escalate_after_days integer NOT NULL DEFAULT 7 CHECK (escalate_after_days BETWEEN 0 AND 90),
            owner text NOT NULL,
            status text NOT NULL CHECK (status IN ('proposed','active','paused','rejected')),
            holds boolean NOT NULL DEFAULT true,
            checked_publication_id uuid,
            {LIFECYCLE_COLUMNS}
        );

        CREATE TABLE di.lens_signals (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            lens_id text NOT NULL REFERENCES di.lens_lenses ON DELETE CASCADE,
            fingerprint text NOT NULL,
            finding_id uuid,
            kpi text NOT NULL,
            slice text NOT NULL,
            place jsonb,
            measures jsonb NOT NULL,
            headline text NOT NULL,
            about text NOT NULL DEFAULT 'figure' CHECK (about IN ('figure','source')),
            measure text,
            month text,
            value numeric,
            objective numeric,
            series jsonb NOT NULL DEFAULT '[]',
            severity integer NOT NULL CHECK (severity BETWEEN 1 AND 3),
            state text NOT NULL DEFAULT 'open'
                CHECK (state IN ('open','acknowledged','snoozed','dismissed','resolved','lens_removed')),
            state_before text,
            owner text,
            since timestamptz NOT NULL,
            loads integer NOT NULL DEFAULT 1,
            first_publication_id uuid NOT NULL,
            last_publication_id uuid NOT NULL,
            quiet_publication_id uuid,
            escalated_at timestamptz,
            snoozed_until timestamptz,
            dismissed_reason text,
            updated_at timestamptz NOT NULL DEFAULT now(),
            UNIQUE (lens_id, fingerprint)
        );
        CREATE INDEX ON di.lens_signals(state);
        CREATE TABLE di.lens_signal_events (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            signal_id uuid NOT NULL REFERENCES di.lens_signals ON DELETE CASCADE,
            action text NOT NULL,
            at timestamptz NOT NULL DEFAULT now(),
            by_person text,
            reason text,
            until timestamptz,
            state text NOT NULL,
            publication_id uuid
        );
        CREATE INDEX ON di.lens_signal_events(signal_id, id);
        CREATE TABLE di.lens_news (
            signal_id uuid NOT NULL REFERENCES di.lens_signals ON DELETE CASCADE,
            what text NOT NULL CHECK (what IN ('opened','escalated','resolved')),
            publication_id uuid NOT NULL,
            told_at timestamptz,
            PRIMARY KEY (signal_id, what, publication_id)
        );

        CREATE TABLE di.lens_subscriptions (
            person text NOT NULL,
            lens_id text NOT NULL REFERENCES di.lens_lenses ON DELETE CASCADE,
            widget text NOT NULL,
            created_at timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY (person, lens_id, widget)
        );

        CREATE TABLE di.lens_alerts (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            owner text NOT NULL,
            widget text NOT NULL,
            title text NOT NULL,
            kpi text NOT NULL,
            slice text NOT NULL,
            op text NOT NULL CHECK (op IN ('below','above','changes_by')),
            value double precision NOT NULL,
            frequency text NOT NULL CHECK (frequency IN ('first_load','every_load')),
            also_tell jsonb NOT NULL DEFAULT '[]',
            channels jsonb NOT NULL DEFAULT '["app"]',
            status text NOT NULL DEFAULT 'on' CHECK (status IN ('on','paused')),
            source jsonb,
            base_value double precision,
            met_loads integer NOT NULL DEFAULT 0,
            told_crossing boolean NOT NULL DEFAULT false,
            last_publication_id uuid,
            {LIFECYCLE_COLUMNS}
        );
        CREATE INDEX ON di.lens_alerts(owner) WHERE deleted_at IS NULL;
        CREATE UNIQUE INDEX lens_alerts_source ON di.lens_alerts(owner, (source->>'statement'))
            WHERE source IS NOT NULL AND deleted_at IS NULL;

        CREATE TABLE di.lens_watches (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            owner text NOT NULL,
            widget text NOT NULL,
            title text NOT NULL,
            kpi text NOT NULL,
            slice text NOT NULL DEFAULT 'Group',
            sources jsonb NOT NULL,
            about text NOT NULL DEFAULT '',
            frequency text NOT NULL CHECK (frequency IN ('digest','live')),
            primed boolean NOT NULL DEFAULT false,
            checked_at timestamptz,
            {LIFECYCLE_COLUMNS}
        );
        CREATE INDEX ON di.lens_watches(owner) WHERE deleted_at IS NULL;
        CREATE TABLE di.lens_watch_items (
            watch_id uuid NOT NULL REFERENCES di.lens_watches ON DELETE CASCADE,
            kind text NOT NULL,
            item_id text NOT NULL,
            title text NOT NULL,
            link text,
            found_at timestamptz NOT NULL DEFAULT now(),
            told_at timestamptz,
            PRIMARY KEY (watch_id, kind, item_id)
        );

        CREATE TABLE di.lens_loads (
            publication_id uuid PRIMARY KEY,
            as_of date NOT NULL,
            day date NOT NULL,
            first_of_day boolean NOT NULL,
            created_at timestamptz NOT NULL DEFAULT now(),
            finished_at timestamptz
        );
        CREATE INDEX ON di.lens_loads(day);
        CREATE TABLE di.lens_told (
            event_id text PRIMARY KEY,
            person text NOT NULL,
            day date NOT NULL,
            kind text NOT NULL,
            tone text NOT NULL,
            severity integer NOT NULL,
            can_act boolean NOT NULL,
            object_type text NOT NULL,
            object_id text NOT NULL,
            text text NOT NULL,
            link text NOT NULL,
            created_at timestamptz NOT NULL DEFAULT now()
        );
        CREATE INDEX ON di.lens_told(person, day);

        CREATE TABLE di.tasks_links (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            status text NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','linked')),
            task_id text UNIQUE,
            task_url text,
            title text NOT NULL,
            kpi text NOT NULL,
            slice text NOT NULL,
            request jsonb NOT NULL,
            op text NOT NULL CHECK (op IN ('gte','lte')),
            target numeric NOT NULL,
            raised_value numeric,
            raised_publication_id uuid NOT NULL,
            raised_as_of date NOT NULL,
            project_id text NOT NULL,
            place text NOT NULL,
            work_area_id text,
            parent_task_id text,
            owner text NOT NULL,
            raiser text NOT NULL,
            watchers jsonb NOT NULL DEFAULT '[]',
            due date NOT NULL,
            room text,
            signal_id uuid,
            playbook text,
            evidence jsonb,
            brain_status text NOT NULL DEFAULT 'open',
            brain_state text,
            synced_at timestamptz,
            {LIFECYCLE_COLUMNS}
        );
        CREATE INDEX ON di.tasks_links(kpi) WHERE deleted_at IS NULL;
        CREATE INDEX ON di.tasks_links(status) WHERE status='pending';
        CREATE TABLE di.tasks_checks (
            link_id uuid NOT NULL REFERENCES di.tasks_links ON DELETE CASCADE,
            publication_id uuid NOT NULL,
            as_of date NOT NULL,
            value numeric,
            verdict text NOT NULL CHECK (verdict IN ('met','not_met','under_review')),
            at timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY (link_id, publication_id)
        );
        CREATE TABLE di.tasks_facts (
            fact_id text PRIMARY KEY,
            link_id uuid NOT NULL REFERENCES di.tasks_links ON DELETE CASCADE,
            publication_id uuid NOT NULL,
            kind text NOT NULL CHECK (kind IN ('target_met','not_met','under_review')),
            at timestamptz NOT NULL DEFAULT now(),
            sent_at timestamptz,
            seq bigint GENERATED ALWAYS AS IDENTITY
        );
        CREATE INDEX ON di.tasks_facts(link_id, seq);
    """)


def downgrade():
    raise RuntimeError("Destructive downgrade is disabled. Restore an approved backup instead.")
