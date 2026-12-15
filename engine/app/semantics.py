"""Readable context is canonical. Embeddings are a version/model-specific search index."""

import hashlib
import json
import logging

from sqlalchemy import text

from app.config import settings
from app.db import all_rows, engine, json_param, one

logger = logging.getLogger(__name__)


def describe_view(view):
    columns = "; ".join(f"{name} ({info['label']}, {info['role']})"
                        for name, info in view["columns"].items())
    date_column = view.get("date_column")
    return (f"analytics.{view['name']}: {view['label']}. Grain: {view['grain']}. "
            + (f"Period filter column: {date_column}. " if date_column else
               "As of the load date; no period filter. ")
            + f"Columns: {columns}.")


def publish_context(batch_id, activate=None):
    """Validate the registry against this load and publish it as a semantic version.

    Every catalogue KPI must compile and return one value, and every dashboard template must
    be drawable, before the publication can become active.
    """
    from app.dashboards import DashboardSpec, validate_spec
    from app.db import publication
    from app.domain import lens_files, library_files, model_for, registry_model
    from app.lenses import validate_lenses
    from app.semantic_model import MetricRequest, compile_request

    cfg = settings()
    model = registry_model()
    registry_bytes = cfg.context_registry.read_bytes()
    folder = cfg.context_registry.parent / "dashboards"
    dashboard_bytes = b"".join(p.read_bytes() for p in [*sorted(folder.glob("*.yaml")),
                                                          *library_files(), *lens_files()])
    version = hashlib.sha256(registry_bytes + dashboard_bytes).hexdigest()[:20]
    with engine("admin").connect() as conn:
        exposed = {}
        for row in conn.execute(text(
                """SELECT table_name,column_name FROM information_schema.columns
                   WHERE table_schema='analytics' AND left(table_name,2)='v_'""")).mappings():
            exposed.setdefault(row["table_name"], set()).add(row["column_name"])
        batch = conn.execute(text("SELECT as_of FROM ops.batches WHERE id=:b"),
                             {"b": batch_id}).mappings().one()
    for name, view in model.views.items():
        if set(view["columns"]) != exposed.get(name, set()):
            missing = set(view["columns"]) ^ exposed.get(name, set())
            raise ValueError(f"Registry and database disagree on {name}: {sorted(missing)}")
    for measure_id, measure in model.measures.items():
        if measure["view"] not in model.views:
            raise ValueError(f"{measure_id} names an unknown view.")
        columns = set(model.columns(measure["view"]))
        unknown = [c for c in measure["drill_columns"] + [measure["drill_order"]]
                   if c not in columns]
        unknown += [d for d in measure.get("drill_path", []) if not model.dimension_column(
            measure["view"], d)]
        if unknown:
            raise ValueError(f"{measure_id} refers to unknown columns or dimensions: {unknown}")
    validate_lenses(model)
    entries = []

    def add(identifier, kind, title, content, binding=None, status="approved",
            review_status="reconciled_to_sample_ledger"):
        entries.append(dict(
            id=identifier, kind=kind, title=title, content=content, origin="reviewed_rule",
            review_status=review_status, status=status, source_description=None,
            binding=json_param(binding or {}), semantic_version=version,
            content_hash=hashlib.sha256(content.encode()).hexdigest()))

    for rule in model.rules:
        add("rule." + rule["id"], "rule", rule["title"], rule["content"])
    for name, view in model.views.items():
        add("view." + name, "view", "analytics." + name, describe_view(view),
            binding={"view": "analytics." + name})
    for measure_id, measure in model.measures.items():
        dimensions = ", ".join(model.measure_dimensions(measure_id))
        add("metric." + measure_id, "metric", measure["label"],
            f"{measure_id}: {measure['definition']} Formula: {measure['formula']}. "
            f"Kind: {measure['kind']}. Unit: {measure.get('unit', 'AED')}. "
            f"Can be broken down by: {dimensions}.",
            binding={"metric_id": measure_id})
    for index, example in enumerate(model.examples):
        body = ("KPI request: " + json.dumps(example["request"]) if "request" in example
                else "PostgreSQL: " + example["sql"])
        add(f"example.{index}", "example", example["question"],
            example["question"] + "\n" + body)
    with engine("admin").begin() as conn:
        conn.execute(text("SELECT pg_advisory_xact_lock(hashtext('syncra-context'))"))
        conn.execute(
            text("""INSERT INTO semantic.models(semantic_version,model)
                    VALUES(:v,CAST(:m AS jsonb)) ON CONFLICT(semantic_version) DO NOTHING"""),
            {"v": version, "m": json_param(model.data)})
        for entry in entries:
            conn.execute(
                text("""INSERT INTO semantic.catalog_entries
                (id,semantic_version,kind,title,content,status,origin,review_status,source_description,binding,content_hash)
                VALUES(:id,:semantic_version,:kind,:title,:content,:status,:origin,:review_status,:source_description,CAST(:binding AS jsonb),:content_hash)
                ON CONFLICT(semantic_version,id) DO NOTHING"""),
                entry,
            )
        for measure_id, measure in model.measures.items():
            compiled, _ = compile_request(
                model, MetricRequest(measures=[measure_id],
                                     group_by=["month"] if measure["kind"] == "series" else []),
                {}, batch["as_of"])
            conn.execute(
                text("""INSERT INTO semantic.metric_definitions
                (id,semantic_version,label,definition,formula,sql_query,unit,grain,scope,default_card,approved)
                VALUES(:id,:v,:label,:definition,:formula,:sql,:unit,:grain,'finance_ledger',false,true)
                ON CONFLICT(semantic_version,id) DO NOTHING"""),
                dict(id=measure_id, v=version, label=measure["label"],
                     definition=measure["definition"], formula=measure["formula"],
                     sql=compiled[0]["sql"], unit=measure.get("unit", "AED"),
                     grain=model.views[measure["view"]]["grain"]))
        pub_id = conn.execute(
            text("""INSERT INTO ops.publications(batch_id,semantic_version)
            VALUES(:batch,:v) ON CONFLICT(batch_id,semantic_version) DO UPDATE
            SET semantic_version=EXCLUDED.semantic_version RETURNING id"""),
            {"batch": batch_id, "v": version},
        ).scalar_one()
    # The publication exists but is not active until every KPI and template runs on it.
    model_for.cache_clear()
    pub = publication(pub_id)
    from app.platform.actor import acting_as, system_actor
    from app.semantic_model import run_request

    for measure_id, measure in model.measures.items():
        request = MetricRequest(measures=[measure_id],
                                group_by=["month"] if measure["kind"] == "series" else [])
        # The check reads every KPI for the whole organisation, whoever publishes the load.
        with acting_as(system_actor("system:verify")):
            dataset = run_request(pub, request, {})
        if measure["kind"] != "series" and len(dataset["rows"]) != 1:
            raise ValueError(f"{measure_id} must return one value.")
    for template_id, raw in model.dashboards.items():
        _, notes = validate_spec(model, DashboardSpec.model_validate(raw))
        if notes:
            raise ValueError(f"Dashboard template {template_id} cannot be drawn: {notes}")
    for template_id in model.templates:
        spec = DashboardSpec.model_validate(model.starting_spec(template_id))
        _, notes = validate_spec(model, spec)
        if notes:
            raise ValueError(f"Library template {template_id} cannot be drawn: {notes}")
    with engine("admin").begin() as conn:
        latest = conn.execute(text(
            """SELECT p.id FROM ops.publications p JOIN ops.batches b ON b.id=p.batch_id
               WHERE p.semantic_version=:v ORDER BY b.as_of DESC LIMIT 1"""),
            {"v": version}).scalar_one()
        activated = activate if activate is not None else latest == pub_id
        if activated:
            conn.execute(
                text("""INSERT INTO ops.active_publication(singleton,publication_id) VALUES(true,:id)
                ON CONFLICT(singleton) DO UPDATE SET publication_id=EXCLUDED.publication_id"""),
                {"id": pub_id})
    if activated:
        from app.lenses import schedule_runs

        schedule_runs(publication(pub_id), "system:lens")  # every lens watches the load that became current
    return {
        "publication_id": str(pub_id), "semantic_version": version,
        "catalog_entries": len(entries), "measures": len(model.measures),
        "views": len(model.views), "dashboards": len(model.dashboards),
    }


def embed_context(model):
    from app.db import publication

    pub = publication()
    model_id = model.embedding_model_id
    rows = all_rows(
        """SELECT c.id,c.title,c.content,c.content_hash FROM semantic.catalog_entries c
        WHERE c.semantic_version=:v AND c.status='approved' AND NOT EXISTS (
            SELECT 1 FROM semantic.context_embeddings e WHERE e.semantic_version=c.semantic_version
            AND e.entry_id=c.id AND e.model_id=:m AND e.content_hash=c.content_hash)
        ORDER BY c.id""",
        {"v": pub["semantic_version"], "m": model_id},
    )
    for offset in range(0, len(rows), 16):
        batch = rows[offset : offset + 16]
        vectors = model.embed_documents([r["title"] + "\n" + r["content"] for r in batch])
        with engine("admin").begin() as conn:
            for row, vector in zip(batch, vectors, strict=True):
                conn.execute(
                    text("""INSERT INTO semantic.context_embeddings
                    (semantic_version,entry_id,model_id,content_hash,embedding)
                    VALUES(:v,:id,:m,:h,CAST(:e AS vector)) ON CONFLICT(semantic_version,entry_id,model_id)
                    DO UPDATE SET embedding=EXCLUDED.embedding,content_hash=EXCLUDED.content_hash,created_at=now()"""),
                    {
                        "v": pub["semantic_version"],
                        "id": row["id"],
                        "m": model_id,
                        "h": row["content_hash"],
                        "e": json.dumps(vector),
                    },
                )
    return {"embedded_entries": len(rows), "model_id": model_id,
            "dimensions": model.embedding_dimensions}


def retrieve(question, pub, model=None):
    """Approved context for a question or instruction. entries holds what every plan needs
    (rules, views, metrics, relationships) and the entries near the question, nearest first;
    matched holds only the near ones: vector neighbours, then keyword hits."""
    params = {"v": pub["semantic_version"], "q": question}
    mandatory = all_rows(
        """SELECT id,title,content,kind,review_status FROM semantic.catalog_entries
        WHERE semantic_version=:v AND status='approved' AND kind IN ('rule','view','metric','relationship') ORDER BY id""",
        params,
    )
    keywords = all_rows(
        """SELECT id,title,content,kind,review_status,
        ts_rank(search_text,plainto_tsquery('english',:q)) AS score FROM semantic.catalog_entries
        WHERE semantic_version=:v AND status='approved'
        ORDER BY score DESC,id LIMIT 8""",
        params,
    )
    vector_rows, mode, warning = [], "keyword_and_exact", None
    if model and model.embeddings_ready:
        indexed = one(
            "SELECT COUNT(*) AS n FROM semantic.context_embeddings WHERE semantic_version=:v AND model_id=:m",
            dict(params, m=model.embedding_model_id),
        )["n"]
        if indexed:
            try:
                vector = model.embed_query(question)
                vector_rows = all_rows(
                    """SELECT c.id,c.title,c.content,c.kind,c.review_status FROM semantic.context_embeddings e
                    JOIN semantic.catalog_entries c ON (c.semantic_version,c.id)=(e.semantic_version,e.entry_id)
                    WHERE e.semantic_version=:v AND e.model_id=:m AND c.status='approved'
                    ORDER BY e.embedding <=> CAST(:e AS vector) LIMIT 8""",
                    dict(params, m=model.embedding_model_id, e=json.dumps(vector)),
                )
                mode = "pgvector_plus_keyword"
            except Exception as error:
                logger.warning("Query embedding failed: %r", error.__cause__ or error)
                warning = "Query embedding unavailable; approved keyword/exact context used."
        else:
            warning = "Context vectors have not been indexed for this model; approved keyword/exact context used."
    else:
        warning = "Embedding deployment not configured; approved keyword/exact context used."
    # A keyword row sharing no word with the question only fills the limit; it is not a
    # match. ts_rank never returns 0: such a row scores 1e-20, a partial match about 0.1.
    matched = unique_rows(vector_rows + [k for k in keywords if k["score"] > 1e-9])
    return {
        "entries": unique_rows(matched + mandatory + keywords),
        "matched": matched,
        "mode": mode,
        "warning": warning,
        "semantic_version": pub["semantic_version"],
    }


def unique_rows(rows):
    """Each entry once, at its first (nearest) position, without the keyword score."""
    unique = {}
    for row in rows:
        unique.setdefault(row["id"], {k: v for k, v in dict(row).items() if k != "score"})
    return list(unique.values())
