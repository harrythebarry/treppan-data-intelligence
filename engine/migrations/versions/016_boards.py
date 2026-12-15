"""The `boards` module (Databoards): boards, pages and tiles, and what hangs on a board.

- di.boards_boards: a board, or a published copy of one (`published_from`). A copy that is unpublished keeps its row
  (`unpublished_at`), so publishing to the same place again revives the same link and followers.
- di.boards_pages, di.boards_tiles: the layout. Positions keep their gaps, so a restored page or tile returns to its place.
  A tile names a widget; nothing here holds a figure.
- di.boards_versions: the layout after each change, for version history.
- di.boards_follows, di.boards_filter_sets, di.boards_subscriptions: one person's own.
- di.boards_templates: templates made from a board; the library's own come from the catalogue.
- di.boards_widgets: tiles made from a sentence that the library does not have: what to draw, never a figure.

Ids are text with a letter first, because a link may carry digits only inside an id.
"""

from alembic import op

from app.platform.lifecycle import LIFECYCLE_COLUMNS

revision = "016"
down_revision = "015"


def upgrade():
    op.execute(f"""
        CREATE FUNCTION di.boards_id(prefix text) RETURNS text LANGUAGE sql VOLATILE AS
            $$ SELECT prefix || '-' || replace(gen_random_uuid()::text, '-', '') $$;

        CREATE TABLE di.boards_boards (
            id text PRIMARY KEY DEFAULT di.boards_id('brd'),
            title text NOT NULL,
            description text,
            owner text NOT NULL,
            scope text NOT NULL DEFAULT 'mine' CHECK (scope IN ('mine','department','company','group')),
            scope_ref text,
            default_page text,
            certified_by text,
            certified_at timestamptz,
            published_from text REFERENCES di.boards_boards(id) ON DELETE CASCADE,
            published_version integer,
            published_at timestamptz,
            unpublished_at timestamptz,
            is_default boolean NOT NULL DEFAULT false,
            {LIFECYCLE_COLUMNS},
            CHECK ((published_from IS NULL) = (scope = 'mine'))
        );
        CREATE INDEX ON di.boards_boards(owner) WHERE deleted_at IS NULL;
        CREATE UNIQUE INDEX boards_one_copy_per_place
            ON di.boards_boards(published_from, scope, COALESCE(scope_ref, ''))
            WHERE published_from IS NOT NULL AND deleted_at IS NULL;
        CREATE UNIQUE INDEX boards_one_default_per_place
            ON di.boards_boards(scope, COALESCE(scope_ref, ''))
            WHERE is_default AND unpublished_at IS NULL AND deleted_at IS NULL;

        CREATE TABLE di.boards_pages (
            id text PRIMARY KEY DEFAULT di.boards_id('pg'),
            board_id text NOT NULL REFERENCES di.boards_boards(id) ON DELETE CASCADE,
            name text NOT NULL,
            position integer NOT NULL,
            filters jsonb NOT NULL DEFAULT '{{}}',
            {LIFECYCLE_COLUMNS}
        );
        CREATE INDEX ON di.boards_pages(board_id, position);

        CREATE TABLE di.boards_tiles (
            id text PRIMARY KEY DEFAULT di.boards_id('tl'),
            board_id text NOT NULL REFERENCES di.boards_boards(id) ON DELETE CASCADE,
            page_id text NOT NULL REFERENCES di.boards_pages(id) ON DELETE CASCADE,
            widget text NOT NULL,
            name text NOT NULL DEFAULT '',
            size text NOT NULL CHECK (size IN ('kpi','half','wide')),
            position integer NOT NULL,
            own_filters jsonb,
            {LIFECYCLE_COLUMNS}
        );
        CREATE INDEX ON di.boards_tiles(page_id, position);
        CREATE INDEX ON di.boards_tiles(board_id);

        CREATE TABLE di.boards_versions (
            board_id text NOT NULL REFERENCES di.boards_boards(id) ON DELETE CASCADE,
            version integer NOT NULL,
            action text NOT NULL,
            layout jsonb NOT NULL,
            made_by text NOT NULL,
            at timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY (board_id, version)
        );

        CREATE TABLE di.boards_follows (
            board_id text NOT NULL,
            person text NOT NULL,
            at timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY (board_id, person)
        );
        CREATE INDEX ON di.boards_follows(person);

        CREATE TABLE di.boards_filter_sets (
            id text PRIMARY KEY DEFAULT di.boards_id('fs'),
            board_id text NOT NULL,
            name text NOT NULL,
            filters jsonb NOT NULL,
            {LIFECYCLE_COLUMNS}
        );
        CREATE INDEX ON di.boards_filter_sets(created_by, board_id) WHERE deleted_at IS NULL;

        CREATE TABLE di.boards_subscriptions (
            id text PRIMARY KEY DEFAULT di.boards_id('sub'),
            kind text NOT NULL CHECK (kind IN ('board','weekly_brief')),
            board_id text,
            cadence text NOT NULL CHECK (cadence IN ('daily','weekly','monthly')),
            weekday integer CHECK (weekday BETWEEN 0 AND 6),
            hour integer NOT NULL CHECK (hour BETWEEN 0 AND 23),
            channels jsonb NOT NULL DEFAULT '["app"]',
            status text NOT NULL DEFAULT 'on' CHECK (status IN ('on','stopped')),
            stopped_reason text,
            next_at timestamptz NOT NULL,
            last_at timestamptz,
            {LIFECYCLE_COLUMNS},
            CHECK ((kind = 'board') = (board_id IS NOT NULL))
        );
        CREATE UNIQUE INDEX boards_one_subscription
            ON di.boards_subscriptions(created_by, kind, COALESCE(board_id, '')) WHERE deleted_at IS NULL;
        CREATE INDEX ON di.boards_subscriptions(next_at) WHERE deleted_at IS NULL AND status = 'on';

        CREATE TABLE di.boards_templates (
            id text PRIMARY KEY DEFAULT di.boards_id('tpl'),
            title text NOT NULL,
            question text NOT NULL DEFAULT '',
            widgets jsonb NOT NULL,
            shared boolean NOT NULL DEFAULT false,
            {LIFECYCLE_COLUMNS}
        );

        CREATE TABLE di.boards_widgets (
            id text PRIMARY KEY DEFAULT di.boards_id('bt'),
            definition jsonb NOT NULL,
            made_by text NOT NULL,
            created_at timestamptz NOT NULL DEFAULT now()
        );
    """)


def downgrade():
    raise RuntimeError("Destructive downgrade is disabled. Restore an approved backup instead.")
