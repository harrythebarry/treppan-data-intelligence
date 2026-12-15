"""Datarooms on the loads, with devbrain's people signed in by token and a Brain in memory.

In a room on receivables at Tréppan Tower: rania (CFO), yusuf (CEO), omar (finance manager) and hana (receivables at
Development) may be members. karim and layla hold the rooms part and only track that figure; yousef holds no rooms part."""

from dataclasses import replace

import pytest

from app.brain.schemas import MeetingSeries, Person, Positions
from app.platform.actor import Position
from tests.access.conftest import access_hooks  # noqa: F401
from tests.lens.conftest import COLLECTIONS, TOWER, days, desk, outbox  # noqa: F401
from tests.test_lenses import drain, tuned  # noqa: F401

OVERDUE = "AR_OVERDUE"
FIGURE = {"kind": "figure", "ref": COLLECTIONS}


class Rooms:
    def __init__(self, desk):  # noqa: F811
        self.desk, self.brain = desk, desk.brain

    def __getattr__(self, name):
        return getattr(self.desk, name)

    def open(self, who="hana", members=("rania",), **more):
        body = {"title": "Collections at Tréppan Tower", "subject": {"kind": "blank"}, "kpi": COLLECTIONS, "slice": TOWER}
        room = self.post(who, "/rooms", {**body, **more}, expect=201)
        for person in members:
            room = self.post(who, f"/rooms/{room['id']}/members", {"person": person})
        return room

    def room(self, who, room):
        return self.ask(who, "GET", f"/rooms/{room['id']}", expect=200).json()

    def say(self, who, room, text=None, expect=201, **more):
        return self.post(who, f"/rooms/{room['id']}/messages", {"text": text, **more} if text else more, expect=expect)

    def thread(self, who, room):
        return self.get(who, f"/rooms/{room['id']}/messages")

    def propose(self, who, room, text="Hold the broker incentive", expect=200, evidence=(FIGURE,), **more):
        return self.post(who, f"/rooms/{room['id']}/decision", {"text": text, "evidence": list(evidence), **more}, expect=expect)

    def close(self, who, room, outcome="decision", expect=200, **more):
        version = self.room(who, room)["version"]
        return self.post(who, f"/rooms/{room['id']}:close", {"outcome": outcome, **more}, version=version, expect=expect)

    def refused(self, who, method, path, code, **more):
        answer = self.ask(who, method, path, **more)
        assert answer.json().get("code") == code, (answer.status_code, answer.text)
        return answer.json()


@pytest.fixture
def rooms(desk, monkeypatch):  # noqa: F811
    from app.modules.boards import places

    places.forget_org()
    stub = desk.brain
    stub.people_by_id["omar"] = (Person("omar", "Omar Haddad", "Finance manager", "OH"), Positions(
        "omar", True, (Position("fc", "group", None),), frozenset({"data.finance:read", "datarooms:open"})))
    stub.series = [MeetingSeries("ser-weekly", "Collections weekly")]
    yield Rooms(desk)
    places.forget_org()


def without_access(rooms, who):  # noqa: F811
    """Brain takes the person's positions away: they are still somebody, and open nothing."""
    person, held = rooms.brain.people_by_id[who]
    rooms.brain.people_by_id[who] = (person, replace(held, positions=()))
