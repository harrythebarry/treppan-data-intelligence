"""A figure stopped by the time limit asks the reader to try again; it never blames their question."""

from contextlib import contextmanager

from sqlalchemy import text

from app import query
from tests.access.conftest import as_brain

D = "/api/data/v1"


def test_a_figure_stopped_by_the_time_limit_is_unavailable_and_not_invalid(client, monkeypatch):
    real = query.analytics_connection

    @contextmanager
    def slow(*args, **kwargs):
        with real(*args, **kwargs) as conn:
            execute = conn.execute

            def late(statement, *params, **more):
                execute(text("SET LOCAL statement_timeout='50ms'"))
                execute(text("SELECT pg_sleep(5)"))
                return execute(statement, *params, **more)

            monkeypatch.setattr(conn, "execute", late)
            yield conn

    def read(path, params):
        return client.get(path, params=params, headers=as_brain("rania", "GET", path))

    path, params = f"{D}/evidence/figure", {"kpi": "AR_OVERDUE", "slice": "Group"}
    assert read(path, params).status_code == 200
    monkeypatch.setattr(query, "analytics_connection", slow)
    stopped = read(path, {"kpi": "AR_OVERDUE_90", "slice": "Group"})
    assert stopped.status_code == 503 and stopped.json()["code"] == "data_unavailable", stopped.text
    assert "Try again" in stopped.json()["detail"]
