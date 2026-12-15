"""The module loader mounts app/modules/<name>/router.py under /api/data/v1, and the migration
chain has one empty revision per module after the platform's."""

import sys

from alembic.config import Config
from alembic.script import ScriptDirectory
from fastapi import FastAPI

from app import modules

CHAIN = ["014", "015", "016", "017", "018", "019", "020", "021", "022", "023"]
NAMES = ["platform", "figures_access", "boards", "lens", "rooms", "evidence", "ask",
         "admin_sources", "brain"]


def test_one_revision_per_module_in_a_fixed_chain():
    script = ScriptDirectory.from_config(Config("alembic.ini"))
    assert script.get_heads() == ["023"]
    for revision, down, name in zip(CHAIN, ["013"] + CHAIN[:-1], NAMES):
        found = script.get_revision(revision)
        assert found.down_revision == down
        assert found.path.endswith(f"{revision}_{name}.py")


def test_the_di_schema_exists_with_the_platform_tables(database):
    from sqlalchemy import text

    from app.db import engine

    with engine("admin").connect() as conn:
        tables = {r[0] for r in conn.execute(text(
            "SELECT tablename FROM pg_tables WHERE schemaname='di'"))}
    assert {"audit", "idempotency", "outbox"} <= tables


def test_the_loader_mounts_every_module_router(tmp_path, monkeypatch):
    package = tmp_path / "fake_modules"
    (package / "widgets").mkdir(parents=True)
    (package / "__init__.py").write_text("")
    (package / "widgets" / "__init__.py").write_text("")
    (package / "widgets" / "router.py").write_text(
        "from fastapi import APIRouter\nrouter = APIRouter(prefix='/widgets')\n"
        "@router.get('')\ndef listing():\n    return {'items': []}\n")
    (package / "_private").mkdir()
    (package / "notes").mkdir()  # no router.py: not a module
    monkeypatch.syspath_prepend(str(tmp_path))
    monkeypatch.setattr(modules, "__file__", str(package / "__init__.py"))
    monkeypatch.setattr(modules, "__name__", "fake_modules")
    app = FastAPI()
    assert modules.mount_modules(app, package="fake_modules") == ["widgets"]
    from app.platform.routes import route_list

    assert {"method": "GET", "path": "/api/data/v1/widgets", "access": None} in route_list(app)
    sys.modules.pop("fake_modules.widgets.router", None)
