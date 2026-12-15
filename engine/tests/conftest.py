"""Integration tests use a disposable database and a small sample ledger, never the demo data.

Sign-in in tests: the `client` fixture signs in as the CFO persona through the development header
(AUTH_MODE=dev, APP_ENV=test); pass `as_persona(...)` to be someone else, or `person_headers(...)`
for a real person token signed with the session's test key. `anonymous` is a client with no
sign-in at all. No key file is written: the pair is generated here for the session.
"""

import os
import time
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

# Tests never use the developer's model settings from .env: an environment variable
# outranks .env, so the keys and the embedding model stay blank, and the embedding size at
# its default, for the whole run. Tests that need a model set one against a mocked transport.
for _key in ("ANTHROPIC_API_KEY", "MODEL_API_KEY", "MODEL_EMBEDDING_API_KEY",
             "MODEL_EMBEDDING_BASE_URL", "MODEL_EMBEDDING", "MODEL_EMBEDDING_QUERY_PREFIX",
             "MODEL_EMBEDDING_DOCUMENT_PREFIX", "AZURE_OPENAI_ENDPOINT", "AZURE_OPENAI_API_KEY"):
    os.environ[_key] = ""
os.environ["EMBEDDING_DIMENSIONS"] = "3072"
os.environ["APP_ENV"] = "test"
os.environ["AUTH_MODE"] = "dev"

# The session's token keys: Brain's private key stays in this process; the engine gets the
# public half through its setting, as it would in production.
from cryptography.hazmat.primitives import serialization  # noqa: E402
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey  # noqa: E402

BRAIN_KEY = Ed25519PrivateKey.generate()
os.environ["BRAIN_TOKEN_PUBLIC_KEY"] = BRAIN_KEY.public_key().public_bytes(
    serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo).decode()
os.environ["BRAIN_TOKEN_PUBLIC_KEY_FILE"] = ""
os.environ["INTERNAL_TOKEN_PUBLIC_KEY"] = ""
os.environ["INTERNAL_TOKEN_PUBLIC_KEY_FILE"] = ""

SAMPLE_SCALE = 0.12
# The engine's own tables emptied before each test; every table in the `di` schema is emptied
# too, found by schema, so a module never edits this file.
APP_TABLES = """app.finding_events, app.findings, ops.lens_signals, ops.lens_runs,
    app.room_messages, app.task_events, app.tasks, app.room_members, app.rooms,
    app.pins, app.dashboard_revisions, app.dashboards, app.messages, app.conversations,
    app.report_revisions, app.reports, app.exports, app.briefs, app.insights,
    ops.job_events, ops.queries, ops.jobs"""


@pytest.fixture(scope="session")
def database(tmp_path_factory):
    from app.config import settings
    from app.db import engine

    original = settings()
    name = f"tdi_test_{os.getpid()}"
    urls = {
        "DATABASE_ADMIN_URL": original.database_admin_url.get_secret_value(),
        "DATABASE_URL": original.database_url.get_secret_value(),
        "ANALYTICS_DATABASE_URL": original.analytics_database_url.get_secret_value(),
    }
    saved = {k: os.environ.get(k) for k in (*urls, "EXPORT_DIR", "INPUT_DIR")}
    admin = create_engine(urls["DATABASE_ADMIN_URL"], isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        conn.execute(text(f"CREATE DATABASE {name}"))
    try:
        for key, value in urls.items():
            os.environ[key] = (
                make_url(value).set(database=name).render_as_string(hide_password=False)
            )
        os.environ["EXPORT_DIR"] = str(tmp_path_factory.mktemp("exports"))
        input_dir = tmp_path_factory.mktemp("input")
        os.environ["INPUT_DIR"] = str(input_dir)
        settings.cache_clear()
        engine.cache_clear()
        # The migrations alter roles, which belong to the server: two runs at once would collide.
        with admin.connect() as turn:
            turn.execute(text("SELECT pg_advisory_lock(hashtext('tdi-test-migrations'))"))
            command.upgrade(Config("alembic.ini"), "head")
            turn.execute(text("SELECT pg_advisory_unlock(hashtext('tdi-test-migrations'))"))
        from app.ingestion import import_data
        from app.platform.actor import acting_as, system_actor
        from app.semantics import publish_context
        from scripts.sample_ledger import generate

        ledger = generate(input_dir, SAMPLE_SCALE)
        with acting_as(system_actor("system:schedule")):
            for batch in import_data():
                publish_context(batch["id"])
        yield {"input_dir": input_dir, "ledger": ledger}
    finally:
        for kind in ("app", "reader", "admin"):
            engine(kind).dispose()
        engine.cache_clear()
        settings.cache_clear()
        for key, value in saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        with admin.connect() as conn:
            conn.execute(text(f"DROP DATABASE {name} WITH (FORCE)"))
        admin.dispose()


def pytest_configure(config):
    config.addinivalue_line("markers", "no_actor: run without the test's default sign-in")


@pytest.fixture(autouse=True)
def signed_in_test(request):
    """A test that calls the engine directly (not through a client) acts as the CFO persona,
    as the engine's tests always assumed. The engine itself has no default person: mark a
    test `no_actor` to run with nobody signed in."""
    if "database" not in request.fixturenames or request.node.get_closest_marker("no_actor"):
        yield None
        return
    from app.identity import set_user
    from app.platform.actor import reset_actor

    request.getfixturevalue("database")
    token = set_user("cfo")
    try:
        yield "cfo"
    finally:
        reset_actor(token)


@pytest.fixture(scope="session")
def oracles(database):
    """The independent oracle for each load folder, keyed by as-of date (ISO text)."""
    from app.oracle import FinanceOracle

    return {folder.name.removeprefix("load_"): FinanceOracle(folder)
            for folder in sorted(database["input_dir"].glob("load_*"))}


@pytest.fixture
def loads(database):
    """The three published loads, oldest first."""
    from app.db import publications

    return publications()


@pytest.fixture
def client(database, monkeypatch):
    from app.db import engine, publications
    from app.identity import clear_cache
    from app.semantic_model import clear_review_cache

    latest = publications()[-1]
    with engine("admin").begin() as conn:
        conn.execute(text(f"TRUNCATE {APP_TABLES} RESTART IDENTITY CASCADE"))
        empty_di_schema(conn)
        conn.execute(text("UPDATE ops.watch_items SET status='open'"))
        conn.execute(text("UPDATE ops.active_publication SET publication_id=:id"),
                     {"id": latest["id"]})
    clear_cache()
    clear_review_cache()
    from app.ai import AzureModels

    # Only the explicit test fixture bypasses configuration; runtime has no fake-model mode.
    monkeypatch.setattr(AzureModels, "require_chat", lambda self: None)
    from fastapi.testclient import TestClient

    from app.identity import set_user
    from app.main import app
    from app.platform.actor import reset_actor
    from app.platform.auth import replays

    replays.clear()
    # The test itself, calling the engine directly, acts as the same person the client signs
    # in as by default.
    token = set_user("cfo")
    try:
        with TestClient(app, headers=as_persona("cfo")) as test_client:
            yield test_client
    finally:
        reset_actor(token)


@pytest.fixture
def anonymous(client):
    """A client that does not sign in, on the same prepared database."""
    from fastapi.testclient import TestClient

    from app.main import app

    with TestClient(app) as test_client:
        yield test_client


def empty_di_schema(conn):
    """Empty every table of the di schema. The audit refuses TRUNCATE through a trigger; the
    administrator's replica role skips triggers for this one statement's transaction."""
    tables = [r[0] for r in conn.execute(text(
        "SELECT format('%I.%I', schemaname, tablename) FROM pg_tables WHERE schemaname='di'"))]
    if tables:
        conn.execute(text("SET LOCAL session_replication_role = replica"))
        conn.execute(text(f"TRUNCATE {', '.join(tables)} RESTART IDENTITY CASCADE"))
        conn.execute(text("SET LOCAL session_replication_role = origin"))


def as_persona(persona_id):
    """Dev sign-in as a seeded persona (AUTH_MODE=dev only)."""
    return {"X-Syncra-Persona": persona_id}


# Activating a load needs the `sources` part; in the dev seed the Data Administrator holds it.
SOURCES = as_persona("data_admin")


def person_token(sub, method, path, pos=None, perms=(), name="Test person", title="",
                 audience="data-engine", key=None, **overrides):
    """A person token as Brain signs it (docs/ARCHITECTURE.md section 3.1), for one call."""
    import jwt

    now = int(time.time())
    claims = {"iss": "brain", "aud": audience, "sub": sub, "iat": now, "exp": now + 60,
              "jti": uuid4().hex, "mth": method.upper(), "pth": path, "name": name,
              "title": title, "pos": pos if pos is not None else [],
              "perms": perms if isinstance(perms, str) else list(perms)}
    claims.update(overrides)
    claims = {k: v for k, v in claims.items() if v is not None}
    return jwt.encode(claims, key or BRAIN_KEY, algorithm="EdDSA")


def person_headers(sub, method, path, **kwargs):
    """`Authorization: Bearer <person token>` for one call to `method path`."""
    return {"Authorization": "Bearer " + person_token(sub, method, path, **kwargs)}


def service_headers(method, path, **overrides):
    """Brain's service token for /internal/v1 routes."""
    return {"Authorization": "Bearer " + person_token(
        "brain", method, path, audience="data-engine-internal", **overrides)}


FULL_ACCESS = {"allowed_businesses": "*", "allowed_projects": "*"}


def scope_for(oracle_scope):
    """The view settings for a scope written as the oracle writes it (None means all)."""
    join = lambda v: "*" if v is None else "|".join(v)  # noqa: E731
    return {"allowed_businesses": join(oracle_scope.get("businesses")),
            "allowed_projects": join(oracle_scope.get("projects"))}
