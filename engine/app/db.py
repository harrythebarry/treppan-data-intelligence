"""Separate state and analytical connections. Model SQL never uses the state/admin role."""

import json
from contextlib import contextmanager
from contextvars import ContextVar
from functools import lru_cache

from sqlalchemy import create_engine, event, text

from app.config import settings

SCOPE_FILTERS = ("business", "entity", "project")
PUBLICATION = """SELECT p.id, p.batch_id, p.semantic_version, p.created_at, b.loaded_at,
                    b.source_as_of, b.as_of, b.label, b.quality, b.files
                 FROM ops.publications p JOIN ops.batches b ON b.id=p.batch_id"""


def json_safe(value):
    return json.loads(json.dumps(value, default=str))


def json_param(value):
    return json.dumps(value, default=str)


_load_box: ContextVar[dict | None] = ContextVar("data_load", default=None)


class _CurrentLoad:
    """The load the current request read, for the request log and the audit. A per-request
    box, so a handler running in a copied context can fill it for the middleware to read."""

    def begin(self):
        return _load_box.set({"id": None})

    def reset(self, token):
        _load_box.reset(token)

    def get(self):
        box = _load_box.get()
        return box["id"] if box else None

    def set(self, value):
        box = _load_box.get()
        if box is None:
            _load_box.set({"id": value})
        else:
            box["id"] = value


current_load = _CurrentLoad()


@lru_cache
def engine(kind="app"):
    cfg = settings()
    urls = {
        "app": cfg.database_url,
        "reader": cfg.analytics_database_url,
        "admin": cfg.database_admin_url,
    }
    created = create_engine(
        urls[kind].get_secret_value(),
        pool_pre_ping=True,
        pool_size=5,
        max_overflow=5,
        connect_args={"connect_timeout": 5},
        json_serializer=json_param,
    )
    if kind == "app":
        event.listen(created, "begin", _stamp_actor)
    return created


def _stamp_actor(conn):
    """Every state transaction carries who is acting, their scope and the domains read so far, so
    stored results record what they were computed from (the triggers of migrations 014 and 015
    read it)."""
    from app.platform.actor import optional_actor
    from app.platform.results import stamp_reads

    actor = optional_actor()
    if actor is None:
        return
    conn.exec_driver_sql(
        "SELECT set_config('syncra.actor', %(a)s, true), "
        "set_config('syncra.actor_scope', %(s)s, true), "
        "set_config('syncra.actor_reads', %(r)s, true)",
        {"a": actor.id, "s": actor.grants_setting, "r": stamp_reads()})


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
    active = one(PUBLICATION + """ JOIN ops.active_publication a ON a.publication_id=p.id
                                 WHERE a.singleton""")
    if active:
        current_load.set(str(active["id"]))
    return active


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


def grants_value(scope):
    """`syncra.grants` for a scope given as the actor's grants, '*', a stored grants dict, or
    the engine's earlier {allowed_businesses, allowed_projects} dict."""
    from app.platform.actor import grants_from_legacy, grants_setting

    if isinstance(scope, dict):
        return grants_setting(grants_from_legacy(scope))
    return grants_setting(scope)


@contextmanager
def analytics_connection(pub, filters=None, scope=None):
    """Pin one load and enforce access and the scope filters inside the exposed views.
    With no scope given, the current actor's; with no actor, no access at all."""
    cfg = settings()
    filters = filters or {}
    if scope is None:
        from app.platform.actor import current_actor

        scope = current_actor().scope
    grants = grants_value(scope)
    with engine("reader").connect() as conn:
        with conn.begin():
            conn.execute(text("SET TRANSACTION READ ONLY"))
            values = {
                "syncra.batch_id": str(pub["batch_id"]),
                "syncra.as_of": str(pub.get("as_of") or ""),
                "syncra.grants": grants,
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
