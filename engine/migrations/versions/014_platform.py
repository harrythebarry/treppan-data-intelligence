"""The platform kernel: scope grants in the finance views, the `di` schema, the append-only
audit, idempotency keys, the outbox, and the scope each stored result was computed under.

The views are recreated from migrations/finance_grants.sql (frozen with this revision);
finance.sql stays as revisions 008 and 010 read it.
"""

from pathlib import Path

from alembic import op

revision = "014"
down_revision = "013"

STORED_RESULTS = ("ops.queries", "app.messages", "app.briefs", "app.insights", "app.exports",
                  "app.report_revisions")


def upgrade():
    op.execute("""
        DROP FUNCTION IF EXISTS analytics.project_ok(text) CASCADE;
        DROP VIEW IF EXISTS analytics._scope CASCADE;
    """)
    op.get_bind().exec_driver_sql(
        (Path(__file__).parents[1] / "finance_grants.sql").read_text())

    op.execute("""
        CREATE SCHEMA di;
        GRANT USAGE ON SCHEMA di TO syncra_app;
        ALTER DEFAULT PRIVILEGES IN SCHEMA di
            GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO syncra_app;
        ALTER DEFAULT PRIVILEGES IN SCHEMA di GRANT USAGE, SELECT ON SEQUENCES TO syncra_app;

        CREATE TABLE di.audit (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            at timestamptz NOT NULL DEFAULT now(),
            actor text NOT NULL,
            actor_kind text NOT NULL,
            previewing text,
            action text NOT NULL,
            object_type text NOT NULL,
            object_id text NOT NULL,
            before jsonb,
            after jsonb,
            reason text,
            scope text NOT NULL,
            scope_hash text NOT NULL,
            load text,
            request_id text
        );
        CREATE INDEX ON di.audit(object_type, object_id, id);
        CREATE INDEX ON di.audit(actor, at DESC);
        CREATE FUNCTION di.audit_is_append_only() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION 'di.audit is append-only';
        END $$;
        CREATE TRIGGER audit_append_only BEFORE UPDATE OR DELETE OR TRUNCATE ON di.audit
            FOR EACH STATEMENT EXECUTE FUNCTION di.audit_is_append_only();
        REVOKE UPDATE, DELETE, TRUNCATE ON di.audit FROM syncra_app;

        CREATE TABLE di.idempotency (
            actor text NOT NULL,
            key text NOT NULL,
            method text NOT NULL,
            path text NOT NULL,
            request_hash text NOT NULL,
            status integer,
            body jsonb,
            created_at timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY(actor, key)
        );
        CREATE INDEX ON di.idempotency(created_at);

        CREATE TABLE di.outbox (
            id text PRIMARY KEY,
            type text NOT NULL,
            at timestamptz NOT NULL DEFAULT now(),
            recipients jsonb NOT NULL,
            object jsonb NOT NULL,
            text text NOT NULL,
            link text,
            channels jsonb NOT NULL DEFAULT '["app"]',
            bundle boolean NOT NULL DEFAULT true,
            claim_token uuid,
            claimed_until timestamptz,
            attempts integer NOT NULL DEFAULT 0,
            acked_at timestamptz
        );
        CREATE INDEX ON di.outbox(at) WHERE acked_at IS NULL;

        CREATE FUNCTION di.stamp_scope() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF NEW.computed_scope IS NULL THEN
                NEW.computed_scope := NULLIF(current_setting('syncra.actor_scope', true), '');
            END IF;
            RETURN NEW;
        END $$;
    """)
    for table in STORED_RESULTS:
        name = table.replace(".", "_")
        op.execute(f"""
            ALTER TABLE {table} ADD COLUMN computed_scope text;
            CREATE TRIGGER {name}_stamp_scope BEFORE INSERT ON {table}
                FOR EACH ROW EXECUTE FUNCTION di.stamp_scope();
        """)


def downgrade():
    raise RuntimeError("Destructive downgrade is disabled. Restore an approved backup instead.")
