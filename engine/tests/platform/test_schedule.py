"""Work the modules do on the clock."""

from __future__ import annotations

import pytest
from sqlalchemy import text

from app.platform import schedule
from app.platform.actor import current_actor


@pytest.fixture(autouse=True)
def empty(monkeypatch):
    monkeypatch.setattr(schedule, "_entries", {})
    monkeypatch.setattr(schedule, "_last", {})


def test_an_entry_runs_as_the_schedule_and_only_as_often_as_it_asks(client):
    ran = []

    def work():
        ran.append(current_actor().id)

    schedule.register("t.work", work, every=600)
    assert schedule.run_due(now=1000.0) == {"t.work": "ran"}
    assert schedule.run_due(now=1300.0) == {}
    assert schedule.run_due(now=1601.0) == {"t.work": "ran"}
    assert ran == ["system:schedule", "system:schedule"]


def test_one_entry_failing_does_not_stop_the_next(client):
    ran = []

    def breaks():
        raise RuntimeError("no")

    def works():
        ran.append(1)

    schedule.register("t.breaks", breaks)
    schedule.register("t.works", works)
    assert schedule.run_due(now=1.0) == {"t.breaks": "failed", "t.works": "ran"} and ran == [1]


def test_an_entry_another_worker_is_running_is_left_to_it(client):
    from app.db import engine

    ran = []

    def work():
        ran.append(1)

    schedule.register("t.held", work)
    with engine().begin() as other:
        other.execute(text("SELECT pg_advisory_xact_lock(hashtext('schedule:t.held'))"))
        assert schedule.run_due(now=1.0) == {"t.held": "busy"}
    assert ran == []


def test_two_modules_cannot_take_one_name():
    schedule.register("t.name", test_an_entry_runs_as_the_schedule_and_only_as_often_as_it_asks)
    with pytest.raises(ValueError):
        schedule.register("t.name", test_one_entry_failing_does_not_stop_the_next)
