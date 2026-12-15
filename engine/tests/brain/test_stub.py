"""The stub other modules test against keeps the contract's rules."""

from __future__ import annotations

from datetime import UTC, date, datetime

import pytest

from app.brain import (
    BrainConflict,
    BrainForbidden,
    BrainInvalid,
    BrainPort,
    BrainUnavailable,
    Fact,
    TaskRequest,
    brain,
    use_brain,
)
from app.brain.stub import StubBrain

TASK = TaskRequest(link_id="lnk-1", project_id="prj-trt", owner_id="layla", due_date=date(2027, 1, 15),
                   title="Bring collections back to plan")
AT = datetime(2026, 12, 16, 6, 10, tzinfo=UTC)


def test_the_stub_is_a_brain_port_and_use_brain_swaps_it_in_and_out():
    stub = StubBrain()
    assert isinstance(stub, BrainPort)
    with use_brain(stub):
        assert brain() is stub
        brain().meta()
    assert stub.calls_to("meta") == [{}]


def test_the_three_load_case_task_raised_marked_done_then_verified():
    stub = StubBrain()
    task = stub.create_task("hana", TASK, "lnk-1")
    assert stub.create_task("hana", TASK, "lnk-1").id == task.id
    assert stub.add_fact(task.id, Fact("f1", "not_met", "load-1", AT)).data_state is None
    stub.mark(task.id, "done")
    assert stub.add_fact(task.id, Fact("f2", "not_met", "load-2", AT)).data_state == "awaiting_figure"
    verified = stub.add_fact(task.id, Fact("f3", "target_met", "load-3", AT))
    assert verified.data_state == "verified"
    repeat = stub.add_fact(task.id, Fact("f3", "target_met", "load-3", AT))
    assert repeat.applied is False and stub.tasks(link_ids=["lnk-1"])[0].data_state == "verified"


def test_the_stub_refuses_what_brain_refuses():
    stub = StubBrain()
    stub.create_task("hana", TASK, "k")
    with pytest.raises(BrainConflict):
        stub.create_task("hana", TaskRequest(**{**TASK.__dict__, "title": "Other"}), "k")
    with pytest.raises(BrainInvalid):
        stub.create_task("hana", TaskRequest(**{**TASK.__dict__, "title": "Reach 90%"}), "k2")
    with pytest.raises(BrainForbidden):
        stub.create_task("ghost", TASK, "k3")
    with pytest.raises(BrainInvalid):
        stub.notify({"id": "e1", "text": "Down 4 points"})
    assert stub.notify({"id": "e2", "text": "Collections below plan"}).duplicate is False
    assert stub.notify({"id": "e2", "text": "Collections below plan"}).duplicate is True
    stub.down = True
    with pytest.raises(BrainUnavailable):
        stub.org()


def test_positions_come_back_for_jobs_that_run_later_as_the_person():
    stub = StubBrain()
    found = stub.positions("layla")
    assert found.active and [p.as_claim() for p in found.positions] == [{"role": "lead", "at": "project", "ref": "prj-trt"}]
    assert stub.positions("nobody") is None
