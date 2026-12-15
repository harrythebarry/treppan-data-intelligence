"""A statement checked against the data: the model says what it claims, code says whether it holds, and only somebody who
covers what was read is told what was found."""

import json

import pytest

from app.ai import AzureModels
from app.claims import ClaimPlan
from app.db import all_rows, engine
from app.errors import ModelUnavailable
from app.modules.rooms import checks
from tests.fakes import FakeModels
from tests.rooms.conftest import COLLECTIONS, FIGURE, TOWER, drain

SAID = "We collected at least 90% of the October instalments"


class Planner(FakeModels):
    """A planner that answers these assertions, and records what it was sent."""

    def __init__(self, *assertions, testable=True, reason=None):
        super().__init__()
        self.assertions, self.testable, self.reason, self.sent = assertions, testable, reason, []

    def structured(self, schema, system, payload):
        assert schema is ClaimPlan
        self.sent.append(payload)
        return ClaimPlan.model_validate({"claim": "The model says 77%", "testable": self.testable, "reason": self.reason,
                                         "assertions": [{"text": "The model says 77%", **a} for a in self.assertions]})


LEVEL = {"kind": "level", "measure": COLLECTIONS, "period": "2026-10", "operator": "ge", "threshold": 90}


@pytest.fixture
def checked(rooms):
    def check(who, room, message, model):
        out = rooms.post(who, f"/rooms/{room['id']}/messages/{message['id']}:check")
        drain(model)
        return out
    return check


def test_without_a_model_the_message_stays_held_and_the_app_says_why(rooms, monkeypatch):
    def none(self):
        raise ModelUnavailable("not set up")
    monkeypatch.setattr(AzureModels, "require_chat", none)
    room = rooms.open()
    m = rooms.say("hana", room, SAID)
    answer = rooms.refused("hana", "POST", f"/rooms/{room['id']}/messages/{m['id']}:check", "data_unavailable")
    assert "evidence" in answer["detail"]
    assert rooms.thread("hana", room)[0]["held"] and all_rows("SELECT * FROM di.rooms_checks") == []


def test_code_decides_and_the_verdict_releases_the_message(rooms, checked):
    room = rooms.open(members=("rania",))
    m = rooms.say("hana", room, SAID)
    rooms.refused("rania", "POST", f"/rooms/{room['id']}/messages/{m['id']}:check", "not_owner")
    model = Planner(LEVEL)
    assert checked("hana", room, m, model)["check"] == {"state": "checking"}
    assert model.sent[0]["claim"] == SAID and set(model.sent[0]["page_filters"]) == {"project"}
    for who in ("hana", "rania"):
        seen = rooms.thread(who, room)[0]
        assert "held" not in seen and seen["text"] == SAID
        assert seen["check"]["verdict"] == "supported" and seen["check"]["load"]["id"] == str(rooms.loads[-1]["id"])
        words = {k: v for k, v in seen["check"].items() if k not in ("load", "at")}     # ids and times hold any number
        assert "77" not in json.dumps(words)            # what the model wrote is nowhere
        assert seen["check"]["findings"][0]["text"].startswith("Collections")
    # Asked again, the same words are not checked twice. New words wait for a check of their own.
    checked("hana", room, m, model)
    assert len(model.sent) == 1
    at = f"/rooms/{room['id']}/messages/{m['id']}"
    edited = rooms.ask("hana", "PATCH", at, json={"text": "We did not collect 90% of the October instalments"}, expect=200).json()
    assert edited["held"] and "check" not in edited and "text" not in rooms.thread("rania", room)[0]


def test_a_contradiction_is_shown_beside_the_statement(rooms, checked):
    room = rooms.open()
    m = rooms.say("hana", room, "We collected 99% in October")
    checked("hana", room, m, Planner({**LEVEL, "operator": "ge", "threshold": 99.9}))
    seen = rooms.thread("rania", room)[0]
    assert seen["check"]["label"] == "Contradicted" and seen["text"]


def test_what_the_data_cannot_decide_stays_held(rooms, checked):
    room = rooms.open()
    m = rooms.say("hana", room, "Buyers are 80% happy")
    checked("hana", room, m, Planner(testable=False, reason="The ledger does not record 80% of moods."))
    mine, other = rooms.thread("hana", room)[0], rooms.thread("rania", room)[0]
    assert mine["held"] and mine["check"]["verdict"] == "not_testable" and mine["check"]["why"] == checks.CANNOT
    assert other["held"] and "text" not in other and "check" not in other
    checked("hana", room, m, Planner(LEVEL))        # it may be tried again
    assert "held" not in rooms.thread("rania", room)[0]


def test_a_check_reads_only_the_rooms_place_and_the_authors_access(rooms, checked):
    room = rooms.open()
    m = rooms.say("hana", room, "Free cash is above 5 million")
    checked("hana", room, m, Planner({"kind": "level", "measure": "FREE_CASH", "operator": "gt", "threshold": 5_000_000}))
    seen = rooms.thread("hana", room)[0]
    assert seen["held"] and seen["check"] == {"state": "failed", "why": checks.ELSEWHERE}
    assert "held" in rooms.thread("rania", room)[0] and "check" not in rooms.thread("rania", room)[0]


def test_a_finding_from_another_domain_is_not_told_to_a_member_without_it(rooms, checked):
    """rania checks a project cost in a receivables room: hana does not see project finance."""
    room = rooms.open("rania", members=("hana", "omar"))
    m = rooms.say("rania", room, "Cost to complete is above 1")
    checked("rania", room, m, Planner({"kind": "level", "measure": "COST_TO_COMPLETE", "operator": "gt", "threshold": 1}))
    assert rooms.thread("omar", room)[0]["check"]["findings"]
    seen = rooms.thread("hana", room)[0]
    assert seen["textHidden"] and seen["check"] == {"state": "done", "hidden": True}


def test_words_changed_while_they_were_checked_are_not_released(rooms, checked):
    room = rooms.open()
    m = rooms.say("hana", room, SAID)
    at = f"/rooms/{room['id']}/messages/{m['id']}"
    rooms.post("hana", at + ":check")
    rooms.ask("hana", "PATCH", at, json={"text": "We collected 12 million"}, expect=200)
    drain(Planner(LEVEL))
    seen = rooms.thread("hana", room)[0]
    assert seen["held"] and "check" not in seen


def test_a_check_that_cannot_finish_says_so(rooms, checked):
    from app.jobs import claim
    from app.worker import handle

    room = rooms.open()
    m = rooms.say("hana", room, SAID)
    rooms.post("hana", f"/rooms/{room['id']}/messages/{m['id']}:check")

    class Broken(FakeModels):
        def structured(self, *a):
            raise RuntimeError("lost")
    handle(claim(), Broken())
    rooms.clock("rooms.checks")
    assert rooms.thread("hana", room)[0]["check"] == {"state": "failed", "why": checks.FAILED}


def test_a_case_shows_to_who_may_open_it_and_the_statement_goes_to_its_author(rooms, monkeypatch):
    from app.modules.rooms import service, thread
    from app.platform.actor import acting_as
    from app.platform.errors import DataError
    from app.platform.people import actor_for_person

    room = rooms.open()
    m = rooms.say("hana", room, SAID, evidence=[FIGURE])
    hana = actor_for_person("hana")
    said = service.statement(hana, room["id"], m["id"])
    assert said["text"] == SAID and said["slice"] == TOWER and set(said["reads"]) == {"receivables"}
    with pytest.raises(DataError):
        service.statement(actor_for_person("rania"), room["id"], m["id"])
    with acting_as(hana), engine().begin() as conn:
        service.link_case(conn, hana, room["id"], m["id"], "case-x")
    monkeypatch.setattr(thread, "case_for", lambda actor, case: {"id": case} if actor.id == "hana" else None)
    assert rooms.thread("hana", room)[0]["claim"] == "case-x"
    other = rooms.thread("rania", room)[0]
    assert not any(k.startswith("claim") for k in other)
