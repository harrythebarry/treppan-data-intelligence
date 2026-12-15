import pytest
from sqlalchemy import text


@pytest.fixture(autouse=True)
def clean_connections(database):
    """ops.connections and ops.jobs are not emptied between tests: start and end without any."""
    from app.db import engine

    def empty():
        with engine("admin").begin() as conn:
            conn.execute(text("DELETE FROM ops.connections"))
            conn.execute(text("DELETE FROM ops.job_events WHERE job_id IN (SELECT id FROM ops.jobs WHERE kind='connection_sync')"))
            conn.execute(text("DELETE FROM ops.jobs WHERE kind='connection_sync'"))

    empty()
    yield
    empty()
