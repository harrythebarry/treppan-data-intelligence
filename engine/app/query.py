"""Read-only SQL boundary, meaning checks and evidence persistence."""

import time

import sqlglot
from sqlalchemy import text
from sqlglot import exp

from app.config import settings
from app.db import analytics_connection, engine, json_param, json_safe
from app.domain import model_for
from app.errors import ServiceError
from app.platform import results
from app.sql_semantics import inspect_sql

ALLOWED_FUNCTIONS = {
    "COUNT", "SUM", "AVG", "MIN", "MAX", "ROUND", "COALESCE", "NULLIF", "UPPER", "LOWER", "TRIM",
    "DATE_TRUNC", "TIMESTAMP_TRUNC", "EXTRACT", "DATE_PART", "CAST", "TRY_CAST", "CASE", "IF",
    "ABS", "CEIL", "CEILING", "FLOOR", "LENGTH", "SUBSTRING", "CONCAT", "ROW_NUMBER", "RANK",
    "DENSE_RANK", "GREATEST", "LEAST", "EXISTS", "AND", "OR", "CURRENT_DATE", "CURRENT_TIMESTAMP",
    "INITCAP",
}
FORBIDDEN = (
    exp.Insert, exp.Update, exp.Delete, exp.Create, exp.Drop, exp.Alter, exp.Command, exp.Into,
    exp.Lock, exp.Merge, exp.Copy, exp.Join, exp.Rollup, exp.Cube, exp.GroupingSets,
)


def validate_sql(sql, parameters=None, filters=None, model=None, trusted=False):
    """Structural guard for every query; the meaning check runs unless the SQL was compiled."""
    parameters = parameters or {}
    if model is None:
        from app.domain import current_model

        model = current_model()
    if len(sql) > 10000:
        raise ServiceError("unsafe_sql", "SQL exceeds the allowed length.")
    try:
        statements = [s for s in sqlglot.parse(sql, read="postgres") if s is not None]
    except sqlglot.errors.ParseError as error:
        raise ServiceError("unsafe_sql", "SQL must be valid PostgreSQL SELECT syntax.") from error
    if len(statements) != 1 or not isinstance(statements[0], (exp.Select, exp.SetOperation)):
        raise ServiceError("unsafe_sql", "Only one SELECT statement is allowed.")
    tree = statements[0]
    if any(isinstance(n, FORBIDDEN) for n in tree.walk()):
        raise ServiceError(
            "unsafe_sql",
            "Writes, locks, joins and subtotal grouping are not permitted. "
            "The views are already joined to their dimensions.",
        )
    ctes = {n.alias.lower() for n in tree.find_all(exp.CTE)}
    physical = []
    for table in tree.find_all(exp.Table):
        if not isinstance(table.this, exp.Identifier):
            raise ServiceError("unsafe_sql", "Table functions are not permitted.")
        if not table.db and table.name.lower() in ctes:
            continue
        if table.catalog or table.db.lower() != "analytics" or table.name.lower() not in model.views:
            raise ServiceError("unsafe_sql", "Only the approved analytics views may be queried.")
        physical.append(table.name.lower())
    if not physical:
        raise ServiceError("unsafe_sql", "Data queries must reference an approved analytics view.")
    for function in tree.find_all(exp.Func):
        name = (
            function.name if isinstance(function, exp.Anonymous) else function.sql_name()
        ).upper()
        if name not in ALLOWED_FUNCTIONS:
            raise ServiceError("unsafe_sql", f"Function {name} is not approved.")
    if any(k.startswith("_syncra") for k in parameters) or any(
            str(p.this or "").lower().startswith("_syncra") for p in tree.find_all(exp.Placeholder)):
        raise ServiceError("unsafe_sql", "Reserved parameter name.")
    if not trusted:
        inspect_sql(sql, parameters, filters, model)
    return sql.strip().rstrip(";")


def source_references(pub, views, columns):
    files = pub.get("files") or {}
    return {
        "load": {"id": str(pub["batch_id"]), "as_of": str(pub.get("as_of") or ""),
                 "label": pub.get("label"), "loaded_at": str(pub.get("loaded_at") or "")},
        "files": {name: info.get("sha256") for name, info in files.items()},
        "views": sorted(views), "columns": sorted(columns),
        "sample": bool((pub.get("quality") or {}).get("sample")),
    }


def execute_query(sql, parameters, pub, filters=None, job_id=None, user_id=None,
                  metadata=None, route="exploratory", scope=None, domains=None):
    """Run one SELECT on the pinned load. `metadata` is supplied by the compiler for
    certified and composed requests; exploratory SQL has its meaning inferred.

    The current actor's levels are checked here (docs/ARCHITECTURE.md section 4): the compiler
    passes the `domains` of its measures; any other SQL is read as the domains of the views it
    names. The rows are the ones every domain is open on, and `scope` can only narrow them."""
    from app.identity import current_user
    from app.modules.figures.domains import domains_of_views, reading_scope
    from app.platform.actor import record_read

    model = model_for(pub["semantic_version"])
    filters = {k: v for k, v in (filters or {}).items() if v not in (None, "")}
    sql = validate_sql(sql, parameters, filters, model, trusted=metadata is not None)
    parsed = sqlglot.parse_one(sql, read="postgres")
    views = {t.name.lower() for t in parsed.find_all(exp.Table)} & set(model.views)
    domains = tuple(domains or domains_of_views(sorted(views)))
    scope = reading_scope(domains, scope)
    record_read(domains, scope)
    cfg = settings()
    start = time.monotonic()
    try:
        with analytics_connection(pub, filters, scope) as conn:
            result = conn.execute(
                text(f"SELECT * FROM ({sql}) AS syncra_bounded LIMIT :_syncra_limit"),
                dict(parameters, _syncra_limit=cfg.max_query_rows + 1),
            )
            columns = list(result.keys())
            rows = [dict(r) for r in result.mappings()]
    except ServiceError:
        raise
    except Exception as error:
        # 57014: stopped by the time limit. The catalogue's own query is not the reader's to correct.
        if metadata is not None and getattr(getattr(error, "orig", None), "sqlstate", "") == "57014":
            raise ServiceError("data_unavailable", "This figure is taking too long to work out. "
                               "Try again in a moment.", 503) from error
        raise ServiceError(
            "query_failed",
            "Analytical query failed or exceeded its execution limit. Review columns and filters.",
        ) from error
    truncated = len(rows) > cfg.max_query_rows
    column_metadata = metadata or inspect_sql(sql, parameters, filters, model)
    sources = {s for m in column_metadata.values() for s in m.get("source_columns", [])}
    evidence = json_safe(
        {
            "columns": columns,
            "column_metadata": column_metadata,
            "source_references": source_references(pub, views, sources),
            "calculation_basis": {
                "currency": "AED",
                "as_of": str(pub.get("as_of") or ""),
                "balances": "as of the load date",
                "route": route,
            },
            "semantic_version": pub["semantic_version"],
            "filters": filters,
            "executed_query": {"sql": sql, "parameters": parameters},
            "rows": rows[: cfg.max_query_rows],
            "data_scope": "finance_ledger",
            "route": route,
            "row_count": min(len(rows), cfg.max_query_rows),
            "truncated": truncated,
            "units": sorted({m["unit"] for m in column_metadata.values() if m.get("unit")}),
            "unit_column": None,
        }
    )
    duration = round((time.monotonic() - start) * 1000)
    with engine().begin() as conn:
        query_id = conn.execute(
            text("""INSERT INTO ops.queries
            (user_id,job_id,publication_id,sql_query,parameters,filters,result,duration_ms,
             computed_reads)
            VALUES(:u,:j,:p,:sql,CAST(:params AS jsonb),CAST(:filters AS jsonb),CAST(:r AS jsonb),:ms,
                   CAST(:reads AS jsonb))
            RETURNING id"""),
            {
                "u": user_id or current_user(),
                "j": job_id,
                "p": pub["id"],
                "sql": sql,
                "params": json_param(parameters),
                "filters": json_param(filters),
                "r": json_param(evidence),
                "ms": duration,
                "reads": results.stamp_reads({d: scope for d in domains}),
            },
        ).scalar_one()
    return dict(evidence, query_id=str(query_id), duration_ms=duration)
