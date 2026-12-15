"""What a meeting said about a tracked figure: a difference with dates and a tolerance, for those who may read it."""

import json

import pytest

from app.brain.schemas import MeetingStatements, Statement
from app.claims import ClaimPlan
from app.db import all_rows
from tests.evidence.conftest import NOW
from tests.fakes import FakeModels
from tests.lens.conftest import outbox
from tests.test_lenses import drain

SAID = "Collections vs plan at Treppan Tower is at least 95%"


class Quiet(FakeModels):
    """A model that finds nothing to test in small talk."""

    def structured(self, schema, system, payload):
        if schema is ClaimPlan:
            return ClaimPlan(claim="", testable=False, assertions=[])
        return super().structured(schema, system, payload)


@pytest.fixture
def meeting(ev, monkeypatch):
    statements = [Statement(id=f"st-{n}", speaker_name="Layla Khoury", text=SAID) for n in range(1, 8)]
    statements.insert(0, Statement(id="st-0", speaker_name="Layla Khoury", text="Good morning everyone"))
    ev.brain.statements["mtg-1"] = MeetingStatements("mtg-1", "Collections review", NOW, None, tuple(statements))
    ev.raised()                                                     # the figure is tracked
    return "/meetings/mtg-1/claims"


def test_at_most_five_statements_are_checked_and_worded_as_a_difference(ev, meeting):
    before = ev.ask("hana", "GET", meeting, expect=200).json()
    assert len(before["items"]) == 8 and not any("verdict" in i for i in before["items"])
    assert ev.ask("hana", "POST", f"{meeting}:check", expect=202).json()["checking"] is True
    drain(Quiet())
    after = ev.ask("hana", "GET", meeting, expect=200).json()
    checked = [i for i in after["items"] if "verdict" in i]
    assert len(checked) == 5 and after["checking"] is False and checked[0]["id"] != "st-0"
    words = checked[0]["difference"]
    assert checked[0]["verdict"] == "contradicted" and "said in the meeting" in words
    assert "said on" in words and "load of" in words and "counts as the same" in words
    assert "wrong" not in words and "Layla" not in words
    stored = json.dumps(all_rows("SELECT * FROM di.evidence_meeting_claims") + outbox(), default=str)
    assert SAID not in stored                                       # the meeting keeps its words; the engine does not


def test_what_was_found_is_only_for_a_reader_who_sees_the_figure(ev, meeting):
    ev.ask("hana", "POST", f"{meeting}:check", expect=202)
    drain(Quiet())
    from sqlalchemy import text

    from app.db import engine

    assert "verdict" in ev.ask("rania", "GET", meeting, expect=200).json()["items"][1]
    with engine().begin() as conn:                                  # as if it had rested on a figure of cash
        conn.execute(text("""UPDATE di.evidence_meeting_claims SET computed_reads='{"cash":"*"}', computed_scope='*'"""))
    cut = ev.ask("layla", "GET", meeting, expect=200)
    assert cut.json()["hiddenCount"] == 5 and "difference" not in cut.text
    assert "difference" in ev.ask("rania", "GET", meeting, expect=200).text


def test_a_meeting_somebody_cannot_read_is_not_there(ev, meeting):
    ev.ask("hana", "GET", "/meetings/mtg-unknown/claims", expect=404)
    ev.ask("yousef", "GET", meeting, expect=403)


def test_a_meeting_claim_holds_no_words_of_the_meeting(ev, meeting):
    made = ev.post("hana", "/claims", {"kpi": "COLLECTIONS_VS_PLAN", "where": "Meeting",
                                       "source": {"meeting": "mtg-1", "statement": "st-1"}}, expect=201)
    assert SAID in made["subject"] and made["verdict"] == "contradicted"
    kept = json.dumps(all_rows("SELECT * FROM di.evidence_checks") + all_rows("SELECT * FROM di.evidence_cases"), default=str)
    assert SAID not in kept
    del ev.brain.statements["mtg-1"]
    assert SAID not in ev.ask("hana", "GET", f"/cases/{made['id']}", expect=200).text
