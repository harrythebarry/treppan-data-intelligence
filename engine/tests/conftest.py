"""Integration tests use a disposable database and a small sample ledger, never the demo data."""

import os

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

SAMPLE_SCALE = 0.12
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
        command.upgrade(Config("alembic.ini"), "head")
        from app.ingestion import import_data
        from app.semantics import publish_context
        from scripts.sample_ledger import generate

        ledger = generate(input_dir, SAMPLE_SCALE)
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
        conn.execute(text("UPDATE ops.watch_items SET status='open'"))
        conn.execute(text("UPDATE ops.active_publication SET publication_id=:id"),
                     {"id": latest["id"]})
    clear_cache()
    clear_review_cache()
    from app.ai import AzureModels

    # Only the explicit test fixture bypasses configuration; runtime has no fake-model mode.
    monkeypatch.setattr(AzureModels, "require_chat", lambda self: None)
    from fastapi.testclient import TestClient

    from app.main import app

    with TestClient(app) as test_client:
        yield test_client


def as_persona(persona_id):
    return {"X-Syncra-Persona": persona_id}


FULL_ACCESS = {"allowed_businesses": "*", "allowed_projects": "*"}


def scope_for(oracle_scope):
    """The view settings for a scope written as the oracle writes it (None means all)."""
    join = lambda v: "*" if v is None else "|".join(v)  # noqa: E731
    return {"allowed_businesses": join(oracle_scope.get("businesses")),
            "allowed_projects": join(oracle_scope.get("projects"))}
