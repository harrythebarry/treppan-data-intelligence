"""devbrain's people signed in for one call each, and a Brain in memory."""

from urllib.parse import unquote
from uuid import uuid4

import pytest

from tests.access.conftest import access_hooks, as_brain  # noqa: F401

D = "/api/data/v1"


class Person:
    """One of devbrain's people. Each call carries a token of its own and, for a write, a key."""

    def __init__(self, client, who, **claims):
        self.client, self.who, self.claims = client, who, claims

    def call(self, method, path, version=None, key=None, **kwargs):
        path = path if path.startswith("/api/") else D + path
        headers = as_brain(self.who, method, unquote(path), **self.claims)
        if method != "GET":
            headers["Idempotency-Key"] = key or uuid4().hex
        if version is not None:
            headers["If-Match"] = str(version)
        return self.client.request(method, path, headers=headers, **kwargs)

    def ok(self, method, path, **kwargs):
        answer = self.call(method, path, **kwargs)
        assert answer.status_code < 300, (answer.status_code, answer.text)
        return answer.json()

    def refused(self, method, path, code, **kwargs):
        answer = self.call(method, path, **kwargs)
        assert answer.json().get("code") == code, (answer.status_code, answer.text)
        return answer.json()

    def all(self, path):
        items, cursor = [], None
        while True:
            page = self.ok("GET", path, params={"cursor": cursor} if cursor else {})
            items += page["items"]
            cursor = page["next"]
            if not cursor:
                return items

    def board(self, title="Cash watch", widgets=("w-free-cash", "w-ar-open")):
        return self.ok("POST", "/boards", json={"title": title, "widgets": list(widgets)})


@pytest.fixture
def stub_brain():
    from app.brain import brain, use_brain
    from app.brain.stub import StubBrain
    from app.modules.boards import places
    from app.platform import people

    before = people._hooks["people"]
    people.set_people_source(lambda person_id: brain().positions(person_id))
    places.forget_org()
    with use_brain(StubBrain()) as stub:
        yield stub
    people.set_people_source(before)
    places.forget_org()


@pytest.fixture
def person(anonymous, loads, stub_brain):
    """person("hana").ok("GET", "/boards")"""
    from app.modules.boards import tiles

    tiles.forget_library()
    return lambda who, **claims: Person(anonymous, who, **claims)


@pytest.fixture
def audited(client):
    from sqlalchemy import text

    from app.db import engine

    def actions(object_id=None):
        with engine().connect() as conn:
            return [r.action for r in conn.execute(text(
                "SELECT action FROM di.audit WHERE CAST(:o AS text) IS NULL OR object_id=:o ORDER BY id"),
                {"o": object_id})]
    return actions
