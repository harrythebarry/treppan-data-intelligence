"""Separate state and analytical connections. Model SQL never uses the state/admin role."""

import json
from contextlib import contextmanager
from functools import lru_cache

from sqlalchemy import create_engine, text

from app.config import settings

SCOPE_FILTERS = ("business", "entity", "project")
PUBLICATION = """SELECT p.id, p.batch_id, p.semantic_version, p.created_at, b.loaded_at,
                    b.source_as_of, b.as_of, b.label, b.quality, b.files
                 FROM ops.publications p JOIN ops.batches b ON b.id=p.batch_id"""


def json_safe(value):
    return json.loads(json.dumps(value, default=str))


def json_param(value):
    return json.dumps(value, default=str)


@lru_cache
def engine(kind="app"):
    cfg = settings()
    urls = {
        "app": cfg.database_url,
        "reader": cfg.analytics_database_url,
        "admin": cfg.database_admin_url,
    }
    return create_engine(
        urls[kind].get_secret_value(),
        pool_pre_ping=True,
        pool_size=5,
        max_overflow=5,
        connect_args={"connect_timeout": 5},
        json_serializer=json_param,
    )


def all_rows(sql, params=None, connection=None):
    if connection is not None:
        return list(connection.execute(text(sql), params or {}).mappings())
    with engine().connect() as conn:
        return list(conn.execute(text(sql), params or {}).mappings())


def one(sql, params=None, connection=None):
    rows = all_rows(sql, params, connection)
    return dict(rows[0]) if rows else None


def publication(publication_id=None):
    """The active publication, or a specific one."""
    if publication_id:
        return one(PUBLICATION + " WHERE p.id=:id", {"id": publication_id})
    return one(PUBLICATION + """ JOIN ops.active_publication a ON a.publication_id=p.id
                                 WHERE a.singleton""")


def publications():
    """Every load that has been published, oldest first."""
    return [dict(r) for r in all_rows(
        PUBLICATION + """ WHERE p.id IN (SELECT DISTINCT ON (batch_id) id FROM ops.publications
                                        ORDER BY batch_id, created_at DESC)
                          ORDER BY b.as_of""")]


def previous_publication(pub):
    """The load before this one, for 'since the last load' comparisons."""
    earlier = [p for p in publications() if p["as_of"] < pub["as_of"]]
    return earlier[-1] if earlier else None


@contextmanager
def analytics_connection(pub, filters=None, scope=None):
    """Pin one load and enforce access and the scope filters inside the exposed views."""
    cfg = settings()
    filters = filters or {}
    if scope is None:
        from app.identity import access

        scope = access()
    with engine("reader").connect() as conn:
        with conn.begin():
            conn.execute(text("SET TRANSACTION READ ONLY"))
            values = {
                "syncra.batch_id": str(pub["batch_id"]),
                "syncra.as_of": str(pub.get("as_of") or ""),
                "syncra.allowed_businesses": scope["allowed_businesses"],
                "syncra.allowed_projects": scope["allowed_projects"],
                "statement_timeout": str(cfg.sql_timeout_ms),
                "TimeZone": cfg.app_timezone,
            }
            for key in SCOPE_FILTERS:
                values[f"syncra.{key}"] = str(filters.get(key) or "")
            for name, value in values.items():
                conn.execute(
                    text("SELECT set_config(:name,:value,true)"), {"name": name, "value": value}
                )
            yield conn
