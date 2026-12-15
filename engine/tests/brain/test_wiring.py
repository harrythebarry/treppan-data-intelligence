from __future__ import annotations

import pytest

from app.brain import Positions, use_brain
from app.brain.stub import StubBrain
from app.brain.wiring import register_people_source
from app.platform import people


@pytest.fixture
def restore_people_source():
    saved = people._hooks["people"]
    yield
    people.set_people_source(saved)


def test_nothing_is_registered_when_brain_is_not_configured(monkeypatch, restore_people_source):
    monkeypatch.delenv("BRAIN_INTEGRATION_URL", raising=False)
    monkeypatch.setenv("BRAIN_INTEGRATION_URL", "")
    people.set_people_source(None)
    assert register_people_source() is False
    assert people._hooks["people"] is None


def test_a_configured_brain_becomes_the_people_source_for_jobs(monkeypatch, restore_people_source):
    monkeypatch.setenv("BRAIN_INTEGRATION_URL", "http://brain.test/internal/data/v1")
    monkeypatch.setenv("BRAIN_SERVICE_TOKEN", "test-only")
    assert register_people_source() is True
    from app.brain.stub import DEFAULT_PEOPLE

    known = next(iter(DEFAULT_PEOPLE))
    with use_brain(StubBrain()):
        assert isinstance(people._hooks["people"](known), Positions)
        assert people._hooks["people"]("nobody-brain-knows") is None
