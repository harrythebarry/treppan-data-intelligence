"""The `rooms` module (Datarooms): rooms, their members, messages and decisions.

- di.rooms_rooms: a room on one KPI and one definite place. `place` is the rows a reader must cover ('*' is the group).
  `version` counts changes a person can collide on; `seq` counts every change, for the live feed.
- di.rooms_about: a room's description. Apart, because a room's row goes into the audit when it is deleted, and a
  description may state a figure.
- di.rooms_members: who is or was in a room, and how far each has read.
- di.rooms_messages: the thread, in the order of `n`. A deleted message keeps its row, so the thread keeps its place.
  `reads` is what the words, card and data rest on (domain -> rows): a reader who does not cover it does not get them.
- di.rooms_checks: a statement checked against the data: the verdict, and what it was computed from.
- di.rooms_decisions, di.rooms_answers, di.rooms_decision_tasks: a proposed decision, who agreed or why not, and the tasks
  it raises once it is recorded. The newest decision is the room's; earlier recorded ones stay.
- di.rooms_notices: what a member is to be told, until it is told.
- di.rooms_prereads: what a meeting's members read beforehand, cut two hours before it meets. It names a load and a
  point in the thread, and holds no figure.
"""

from alembic import op

from app.platform.lifecycle import LIFECYCLE_COLUMNS

revision = "018"
down_revision = "017"


def upgrade():
    op.execute(f"""
        CREATE FUNCTION di.rooms_id(prefix text) RETURNS text LANGUAGE sql VOLATILE AS
            $$ SELECT prefix || '-' || replace(gen_random_uuid()::text, '-', '') $$;

        CREATE TABLE di.rooms_rooms (
            id text PRIMARY KEY DEFAULT di.rooms_id('room'),
            title text NOT NULL,
            subject_kind text NOT NULL CHECK (subject_kind IN ('figure','signal','case','blank')),
            subject_ref text NOT NULL,
            kpi text NOT NULL,
            slice text NOT NULL,
            place text NOT NULL CHECK (place NOT IN ('', '[]')),
            owner text NOT NULL,
            state text NOT NULL DEFAULT 'opened'
                CHECK (state IN ('opened','discussing','decision_proposed','closed','archived')),
            outcome text CHECK (outcome IN ('decision','tasks','none')),
            filed_kind text CHECK (filed_kind IN ('department','project')),
            filed_ref text,
            closed_at timestamptz,
            closed_by text,
            seq bigint NOT NULL DEFAULT 1,
            series_id text,
            series_name text,
            meets_at timestamptz,
            repeat_days integer CHECK (repeat_days BETWEEN 1 AND 92),
            {LIFECYCLE_COLUMNS},
            CHECK ((state IN ('closed','archived')) = (closed_at IS NOT NULL)),
            CHECK ((closed_at IS NULL) = (outcome IS NULL)),
            CHECK ((filed_kind IS NULL) = (filed_ref IS NULL)),
            CHECK ((series_id IS NULL) = (meets_at IS NULL))
        );
        CREATE INDEX ON di.rooms_rooms(kpi) WHERE deleted_at IS NULL;
        CREATE INDEX ON di.rooms_rooms(meets_at) WHERE deleted_at IS NULL AND meets_at IS NOT NULL;

        CREATE TABLE di.rooms_about (
            room_id text PRIMARY KEY REFERENCES di.rooms_rooms(id) ON DELETE CASCADE,
            words text NOT NULL
        );

        CREATE TABLE di.rooms_members (
            room_id text NOT NULL REFERENCES di.rooms_rooms(id) ON DELETE CASCADE,
            person text NOT NULL,
            role text NOT NULL DEFAULT '',
            position integer NOT NULL,
            added_by text NOT NULL,
            joined_at timestamptz NOT NULL DEFAULT now(),
            read_at timestamptz NOT NULL DEFAULT now(),
            digested_at timestamptz,
            removed_at timestamptz,
            removed_by text,
            PRIMARY KEY (room_id, person)
        );
        CREATE INDEX ON di.rooms_members(person) WHERE removed_at IS NULL;

        CREATE TABLE di.rooms_messages (
            id text PRIMARY KEY DEFAULT di.rooms_id('msg'),
            n bigint GENERATED ALWAYS AS IDENTITY,
            room_id text NOT NULL REFERENCES di.rooms_rooms(id) ON DELETE CASCADE,
            author text NOT NULL,
            at timestamptz NOT NULL DEFAULT now(),
            text text,
            evidence jsonb NOT NULL DEFAULT '[]',
            card jsonb,
            data jsonb,
            reads jsonb NOT NULL DEFAULT '{{}}',
            held boolean NOT NULL DEFAULT false,
            shown_at timestamptz,
            claim text,
            edited_at timestamptz,
            deleted_at timestamptz,
            deleted_by text,
            cleared_at timestamptz,
            CHECK (held = (shown_at IS NULL) OR deleted_at IS NOT NULL)
        );
        CREATE UNIQUE INDEX ON di.rooms_messages(room_id, n);
        CREATE INDEX ON di.rooms_messages(deleted_at) WHERE deleted_at IS NOT NULL AND cleared_at IS NULL;

        CREATE TABLE di.rooms_checks (
            id text PRIMARY KEY DEFAULT di.rooms_id('chk'),
            n bigint GENERATED ALWAYS AS IDENTITY,
            message_id text NOT NULL REFERENCES di.rooms_messages(id) ON DELETE CASCADE,
            words text NOT NULL,
            asked_by text NOT NULL,
            at timestamptz NOT NULL DEFAULT now(),
            job_id uuid,
            state text NOT NULL DEFAULT 'checking' CHECK (state IN ('checking','done','failed','dropped')),
            result jsonb,
            error text,
            publication_id uuid,
            reads jsonb,
            finished_at timestamptz
        );
        CREATE INDEX ON di.rooms_checks(message_id, n);

        CREATE TABLE di.rooms_decisions (
            id text PRIMARY KEY DEFAULT di.rooms_id('dec'),
            n bigint GENERATED ALWAYS AS IDENTITY,
            room_id text NOT NULL REFERENCES di.rooms_rooms(id) ON DELETE CASCADE,
            text text NOT NULL,
            proposer text NOT NULL,
            at timestamptz NOT NULL DEFAULT now(),
            evidence jsonb NOT NULL CHECK (jsonb_array_length(evidence) > 0),
            reads jsonb NOT NULL DEFAULT '{{}}',
            withdrawn_at timestamptz,
            recorded_at timestamptz,
            recorded_by text,
            CHECK (withdrawn_at IS NULL OR recorded_at IS NULL)
        );
        CREATE UNIQUE INDEX ON di.rooms_decisions(room_id, n);

        CREATE TABLE di.rooms_answers (
            decision_id text NOT NULL REFERENCES di.rooms_decisions(id) ON DELETE CASCADE,
            person text NOT NULL,
            agrees boolean NOT NULL,
            reason text,
            at timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY (decision_id, person),
            CHECK (agrees = (reason IS NULL))
        );

        CREATE TABLE di.rooms_decision_tasks (
            id text PRIMARY KEY DEFAULT di.rooms_id('dt'),
            decision_id text NOT NULL REFERENCES di.rooms_decisions(id) ON DELETE CASCADE,
            position integer NOT NULL,
            title text NOT NULL,
            owner text NOT NULL,
            due date NOT NULL,
            target double precision NOT NULL,
            direction text CHECK (direction IN ('min','max')),
            state text NOT NULL DEFAULT 'proposed' CHECK (state IN ('proposed','raising','raised','refused')),
            raised_by text,
            task_id text,
            problem text,
            attempts integer NOT NULL DEFAULT 0,
            next_at timestamptz
        );
        CREATE UNIQUE INDEX ON di.rooms_decision_tasks(decision_id, position);
        CREATE INDEX ON di.rooms_decision_tasks(next_at) WHERE state = 'raising';

        CREATE TABLE di.rooms_notices (
            id text PRIMARY KEY,
            room_id text NOT NULL REFERENCES di.rooms_rooms(id) ON DELETE CASCADE,
            person text NOT NULL,
            kind text NOT NULL CHECK (kind IN ('decision','closed','reopened','invited','preread')),
            at timestamptz NOT NULL DEFAULT now(),
            settled_at timestamptz
        );
        CREATE INDEX ON di.rooms_notices(at) WHERE settled_at IS NULL;

        CREATE TABLE di.rooms_prereads (
            room_id text NOT NULL REFERENCES di.rooms_rooms(id) ON DELETE CASCADE,
            meets_at timestamptz NOT NULL,
            cut_at timestamptz NOT NULL DEFAULT now(),
            publication_id uuid NOT NULL,
            last_n bigint NOT NULL DEFAULT 0,
            decision_id text,
            PRIMARY KEY (room_id, meets_at)
        );
    """)


def downgrade():
    raise RuntimeError("Destructive downgrade is disabled. Restore an approved backup instead.")
