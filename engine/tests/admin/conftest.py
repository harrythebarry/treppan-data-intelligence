import pytest  # noqa: E402
from sqlalchemy import text  # noqa: E402

from tests.access.conftest import access_hooks  # noqa: F401


@pytest.fixture(autouse=True)
def no_probe_changes_left_behind(database):
    """ops.watch_items is not emptied between tests; the ones these tests add are removed."""
    yield
    from app.db import engine
    from app.semantic_model import clear_review_cache

    with engine("admin").begin() as conn:
        conn.execute(text("DELETE FROM ops.watch_items WHERE subject='probe'"))
    clear_review_cache()


@pytest.fixture(autouse=True)
def no_connections_left_behind(database):
    """ops.connections is not emptied between tests either."""
    from app.db import engine

    yield
    with engine("admin").begin() as conn:
        conn.execute(text("DELETE FROM ops.connections"))
