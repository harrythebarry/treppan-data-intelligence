CREATE EXTENSION IF NOT EXISTS vector;
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
CREATE SCHEMA raw;
CREATE SCHEMA analytics;
CREATE SCHEMA semantic;
CREATE SCHEMA app;
CREATE SCHEMA ops;

CREATE TABLE ops.batches (
    id uuid PRIMARY KEY, fingerprint text UNIQUE NOT NULL,
    state text NOT NULL CHECK (state IN ('importing','ready','failed')),
    files jsonb NOT NULL, quality jsonb NOT NULL DEFAULT '{}',
    loaded_at timestamptz NOT NULL DEFAULT now(), source_as_of timestamptz
);
CREATE TABLE ops.publications (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(), batch_id uuid NOT NULL REFERENCES ops.batches,
    semantic_version text NOT NULL, created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE(batch_id, semantic_version)
);
CREATE TABLE ops.active_publication (
    singleton boolean PRIMARY KEY DEFAULT true CHECK(singleton),
    publication_id uuid NOT NULL REFERENCES ops.publications
);
CREATE TABLE raw.order_details (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    batch_id uuid NOT NULL REFERENCES ops.batches, row_number integer NOT NULL,
    payload jsonb NOT NULL, UNIQUE(batch_id,row_number)
);
CREATE TABLE raw.order_status_summary (LIKE raw.order_details INCLUDING ALL);
ALTER TABLE raw.order_status_summary ADD FOREIGN KEY(batch_id) REFERENCES ops.batches;

CREATE TABLE analytics.order_snapshot (
    id uuid NOT NULL UNIQUE, batch_id uuid NOT NULL REFERENCES ops.batches,
    order_code text NOT NULL, parent_order text, buyer text, country text,
    product text, style text, issue_date date, order_status text, delivery_status text,
    ordered_pieces numeric(24,3), shipped_pieces numeric(24,3),
    unit text, has_summary boolean NOT NULL,
    reconciliation jsonb NOT NULL DEFAULT '{}', quality jsonb NOT NULL DEFAULT '{}',
    PRIMARY KEY(batch_id,order_code)
);
CREATE TABLE analytics.procurement_process_snapshot (
    batch_id uuid NOT NULL, source_record_id bigint NOT NULL, order_code text NOT NULL,
    supplier_key text, supplier_name text, po_reference text, process text,
    article_code text, article_name text, color text, size text, unit text,
    recorded_quantity numeric(24,3), recorded_received numeric(24,3),
    recorded_issued numeric(24,3),
    PRIMARY KEY(batch_id,source_record_id),
    FOREIGN KEY(batch_id,order_code) REFERENCES analytics.order_snapshot(batch_id,order_code)
);
CREATE INDEX ON analytics.procurement_process_snapshot(batch_id,order_code);
CREATE INDEX ON analytics.procurement_process_snapshot(batch_id,supplier_key);

CREATE VIEW analytics._orders_scoped AS
SELECT o.* FROM analytics.order_snapshot o
WHERE o.batch_id=NULLIF(current_setting('syncra.batch_id',true),'')::uuid
  AND (NULLIF(current_setting('syncra.buyer',true),'') IS NULL
       OR lower(o.buyer)=lower(current_setting('syncra.buyer',true)))
  AND (NULLIF(current_setting('syncra.country',true),'') IS NULL
       OR lower(o.country)=lower(current_setting('syncra.country',true)))
  AND (NULLIF(current_setting('syncra.product',true),'') IS NULL
       OR lower(o.product)=lower(current_setting('syncra.product',true)))
  AND (NULLIF(current_setting('syncra.style',true),'') IS NULL
       OR lower(o.style)=lower(current_setting('syncra.style',true)))
  AND (NULLIF(current_setting('syncra.order_status',true),'') IS NULL
       OR lower(o.order_status)=lower(current_setting('syncra.order_status',true)))
  AND (NULLIF(current_setting('syncra.date_from',true),'') IS NULL
       OR o.issue_date>=NULLIF(current_setting('syncra.date_from',true),'')::date)
  AND (NULLIF(current_setting('syncra.date_to',true),'') IS NULL
       OR o.issue_date<=NULLIF(current_setting('syncra.date_to',true),'')::date)
  AND ((NULLIF(current_setting('syncra.supplier',true),'') IS NULL
        AND NULLIF(current_setting('syncra.process',true),'') IS NULL)
       OR EXISTS (
          SELECT 1 FROM analytics.procurement_process_snapshot p
          WHERE p.batch_id=o.batch_id AND p.order_code=o.order_code
            AND (NULLIF(current_setting('syncra.supplier',true),'') IS NULL
                 OR p.supplier_key=lower(current_setting('syncra.supplier',true)))
            AND (NULLIF(current_setting('syncra.process',true),'') IS NULL
                 OR lower(p.process)=lower(current_setting('syncra.process',true)))
       ));

CREATE VIEW analytics.v_orders AS
SELECT id,order_code,parent_order,buyer,country,product,style,issue_date,
       order_status,delivery_status,ordered_pieces,shipped_pieces,unit,reconciliation
FROM analytics._orders_scoped WHERE has_summary;

CREATE VIEW analytics.v_order_directory AS
SELECT id,order_code,parent_order,buyer,country,style,has_summary,quality
FROM analytics._orders_scoped;

CREATE VIEW analytics.v_procurement_process AS
SELECT p.source_record_id,p.order_code,p.supplier_key,p.supplier_name,p.po_reference,
       p.process,p.article_code,p.article_name,p.color,p.size,p.unit,
       p.recorded_quantity,p.recorded_received,p.recorded_issued,
       o.buyer,o.country,o.product,o.style,o.issue_date,o.order_status
FROM analytics.procurement_process_snapshot p
JOIN analytics._orders_scoped o USING(batch_id,order_code)
WHERE o.has_summary
  AND (NULLIF(current_setting('syncra.supplier',true),'') IS NULL
       OR p.supplier_key=lower(current_setting('syncra.supplier',true)))
  AND (NULLIF(current_setting('syncra.process',true),'') IS NULL
       OR lower(p.process)=lower(current_setting('syncra.process',true)))
  AND (NULLIF(current_setting('syncra.unit',true),'') IS NULL
       OR p.unit=upper(current_setting('syncra.unit',true)));

CREATE TABLE semantic.catalog_entries (
    id text NOT NULL, semantic_version text NOT NULL, kind text NOT NULL,
    title text NOT NULL, content text NOT NULL,
    status text NOT NULL CHECK(status IN ('approved','draft')),
    origin text NOT NULL, source_description text, binding jsonb NOT NULL DEFAULT '{}',
    content_hash text NOT NULL, search_text tsvector GENERATED ALWAYS AS
        (to_tsvector('english',title || ' ' || content)) STORED,
    PRIMARY KEY(semantic_version,id)
);
CREATE INDEX ON semantic.catalog_entries USING gin(search_text);
CREATE TABLE semantic.metric_definitions (
    id text NOT NULL, semantic_version text NOT NULL, label text NOT NULL,
    definition text NOT NULL, formula text NOT NULL, sql_query text NOT NULL,
    unit text NOT NULL, grain text NOT NULL, scope text NOT NULL,
    default_card boolean NOT NULL DEFAULT false, approved boolean NOT NULL,
    PRIMARY KEY(semantic_version,id)
);
CREATE TABLE semantic.entity_aliases (
    semantic_version text NOT NULL, entity_type text NOT NULL, canonical_key text NOT NULL,
    display_name text NOT NULL, variants jsonb NOT NULL,
    PRIMARY KEY(semantic_version,entity_type,canonical_key)
);
CREATE TABLE semantic.context_embeddings (
    semantic_version text NOT NULL, entry_id text NOT NULL, model_id text NOT NULL,
    content_hash text NOT NULL, embedding vector(3072) NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY(semantic_version,entry_id,model_id),
    FOREIGN KEY(semantic_version,entry_id) REFERENCES semantic.catalog_entries(semantic_version,id)
);

CREATE TABLE app.conversations (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(), user_id text NOT NULL,
    assistant_type text NOT NULL CHECK(assistant_type IN ('analytics','reports')),
    title text NOT NULL DEFAULT 'New conversation', created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE app.messages (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(), conversation_id uuid NOT NULL REFERENCES app.conversations,
    question text NOT NULL, response jsonb, created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE app.reports (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(), user_id text NOT NULL,
    title text NOT NULL, conversation_id uuid REFERENCES app.conversations,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE app.report_revisions (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(), report_id uuid NOT NULL REFERENCES app.reports,
    revision integer NOT NULL, publication_id uuid NOT NULL REFERENCES ops.publications,
    question text NOT NULL, template_id text NOT NULL, spec jsonb NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(), UNIQUE(report_id,revision)
);
CREATE TABLE app.briefs (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(), user_id text NOT NULL, day date NOT NULL,
    publication_id uuid NOT NULL REFERENCES ops.publications, revision integer NOT NULL,
    content jsonb NOT NULL, created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE(user_id,day,publication_id,revision)
);
CREATE TABLE app.insights (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(), user_id text NOT NULL,
    publication_id uuid NOT NULL REFERENCES ops.publications, target_type text NOT NULL,
    target_id text NOT NULL, content jsonb NOT NULL, created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE app.exports (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(), user_id text NOT NULL,
    report_revision_id uuid NOT NULL REFERENCES app.report_revisions,
    relative_path text, content_sha256 text, created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE ops.jobs (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(), user_id text NOT NULL,
    kind text NOT NULL, publication_id uuid NOT NULL REFERENCES ops.publications,
    payload jsonb NOT NULL, status text NOT NULL DEFAULT 'queued'
        CHECK(status IN ('queued','running','retrying','needs_clarification','succeeded','failed')),
    attempts integer NOT NULL DEFAULT 0, lease_token uuid, lease_until timestamptz,
    idempotency_key text, result jsonb, error jsonb,
    created_at timestamptz NOT NULL DEFAULT now(), updated_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE(user_id,kind,idempotency_key)
);
CREATE INDEX ON ops.jobs(status,created_at);
CREATE TABLE ops.job_events (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    job_id uuid NOT NULL REFERENCES ops.jobs, stage text NOT NULL,
    detail jsonb NOT NULL DEFAULT '{}', created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE ops.queries (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(), user_id text NOT NULL,
    job_id uuid REFERENCES ops.jobs, publication_id uuid NOT NULL REFERENCES ops.publications,
    sql_query text NOT NULL, parameters jsonb NOT NULL, filters jsonb NOT NULL,
    result jsonb NOT NULL, duration_ms integer NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);
