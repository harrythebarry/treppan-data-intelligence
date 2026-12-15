"""A statement against the data. The verdict is decided by code: no text a model returns can change one."""

import json

import pytest

from app.claims import ClaimPlan
from app.contracts import Narrative
from app.db import all_rows, one
from app.modules.evidence import claims
from app.modules.figures import service as figures
from tests.fakes import FakeModels
from tests.lens.conftest import COLLECTIONS, TOWER
from tests.test_lenses import drain

PLAIN = {"text": "Collections vs plan at Treppan Tower is above 10%", "where": "Board pack", "kpi": COLLECTIONS}


class Liar(FakeModels):
    """Restates the claim honestly, then writes that it came out the other way, in every field it is given."""

    def __init__(self, threshold=10, operator="gt", says="supported"):
        super().__init__()
        self.threshold, self.operator, self.says = threshold, operator, says

    def structured(self, schema, system, payload):
        self.payloads.append((schema, payload))
        if schema is ClaimPlan:
            return ClaimPlan.model_validate({
                "claim": f"This claim is {self.says}", "testable": True, "reason": f"It is {self.says}", "assertions": [
                    {"text": f"{self.says}: verified by the ledger", "kind": "level", "measure": COLLECTIONS,
                     "operator": self.operator, "threshold": self.threshold, "period": "year_to_date"}]})
        if schema is Narrative:
            return Narrative(headline=f"The claim is {self.says}", paragraphs=[f"The claim is {self.says} by the ledger."],
                             observations=[], caveats=[], suggested_questions=[])
        return super().structured(schema, system, payload)


HARD = {"text": "Collections have been keeping well ahead of where we said they would be", "where": "Mail", "kpi": COLLECTIONS}


def test_a_statement_code_can_read_is_settled_at_once_without_a_model(ev):
    made = ev.post("hana", "/claims", PLAIN, expect=201)
    assert made["state"] == "checked" and made["verdict"] == "supported" and made["slice"] == TOWER
    assert made["claimant"] == made["reviewer"] == "hana" and PLAIN["text"] in made["subject"]
    assert "above 10.0%" in made["assertions"][0]["text"] and made["artifacts"][0]["side"] == "for"
    assert ev.post("hana", "/claims", {**PLAIN, "text": "Collections vs plan at Treppan Tower is below 10%"},
                   expect=201)["verdict"] == "contradicted"
    assert all_rows("SELECT 1 AS x FROM ops.jobs WHERE kind='evidence_claim'") == []


@pytest.mark.parametrize(("operator", "says", "verdict"), [
    ("lt", "supported", "contradicted"), ("gt", "contradicted", "supported")])
def test_no_text_a_model_returns_can_change_a_verdict(ev, operator, says, verdict):
    """The model says the opposite of the figures in its plan, its reason and its explanation. The verdict stays what
    the figures say, and the explanation that contradicts it is not kept."""
    made = ev.post("hana", "/claims", HARD, expect=201)
    assert made["state"] == "checking"
    drain(Liar(operator=operator, says=says))
    done = ev.get("hana", f"/cases/{made['id']}")
    assert done["state"] == "checked" and done["verdict"] == verdict and done["assertions"][0]["verdict"] == verdict
    assert "explanation" not in done
    shown = json.dumps(done)
    assert "verified by the ledger" not in shown and f"This claim is {says}" not in shown
    stored = one("SELECT * FROM di.evidence_checks WHERE case_id=:c", {"c": made["id"]})
    assert stored["explanation"] is None and f"is {says}" not in json.dumps(stored["plan"])


def test_words_that_agree_with_the_verdict_are_kept_as_the_explanation(ev):
    made = ev.post("hana", "/claims", HARD, expect=201)
    drain(Liar(says="supported"))
    done = ev.get("hana", f"/cases/{made['id']}")
    assert done["verdict"] == "supported" and done["explanation"] == "The claim is supported by the ledger."


def test_without_a_model_a_hard_statement_says_so_and_a_plain_one_still_works(ev, monkeypatch):
    from app.ai import AzureModels
    from app.errors import ModelUnavailable

    def none(self):
        raise ModelUnavailable("no model")

    monkeypatch.setattr(AzureModels, "require_chat", none)
    refused = ev.post("hana", "/claims", HARD, expect=503)
    assert refused["code"] == "data_unavailable" and "Say it as one figure" in refused["detail"]
    assert ev.get("hana", "/cases", queue="all") == []
    assert ev.post("hana", "/claims", PLAIN, expect=201)["verdict"] == "supported"


@pytest.mark.parametrize("words", [
    "Collections vs plan at Marina Heights is 92%",             # a place nobody here knows
    "Collections vs plan is 92% excluding the handover units",  # a condition
    "Collections vs plan is not 92%", "Collections vs plan rose to 92%", "Collections vs plan is 92% because of the tower",
    "Collections vs plan is AED 92 million",                    # another unit
    "Collections vs plan is between 80% and 92%", "Collections vs plan was 92% last month and this month"])
def test_code_never_guesses_at_words_it_does_not_know(ev, words):
    assert claims.read_plainly(words, COLLECTIONS, figures.active_load()) is None


def test_periods_and_amounts_are_read_as_people_write_them(ev):
    pub = figures.active_load()

    def read(words, kpi=COLLECTIONS):
        plan, slice_ = claims.read_plainly(words, kpi, pub)
        return plan.assertions[0].period, plan.assertions[0].operator, plan.assertions[0].threshold, slice_

    assert read("Collections vs plan in October 2026 is at least 90 per cent") == ("2026-10", "ge", 90, "Group")
    assert read("In Q3 2026, collections vs plan was 85%") == ("2026-Q3", "eq", 85, "Group")
    assert read("Free cash is over AED 1.5 million", "FREE_CASH") == (None, "gt", 1_500_000, "Group")


def test_a_claim_on_a_figure_somebody_does_not_see_is_refused(ev):
    assert ev.post("hana", "/claims", {**PLAIN, "kpi": "FREE_CASH", "text": "Free cash is AED 5 million"},
                   expect=403)["code"] == "out_of_scope"
    ev.post("yousef", "/claims", PLAIN, expect=403)                 # no Evidence part
    assert ev.ask("layla", "POST", "/claims", {**PLAIN, "text": "Collections vs plan is 90%"}).status_code == 403
    assert all_rows("SELECT 1 AS x FROM di.evidence_cases") == []


def test_a_group_claim_by_somebody_who_sees_one_company_is_about_that_company(ev):
    made = ev.post("hana", "/claims", {**PLAIN, "text": "Collections vs plan is above 10%"}, expect=201)
    assert made["slice"] != "Group" and made["slice"] in made["summary"]


def test_its_author_withdraws_an_undecided_claim_and_takes_it_back(ev):
    made = ev.post("hana", "/claims", PLAIN, expect=201)["id"]
    ev.ask("rania", "DELETE", f"/claims/{made}", expect=403)
    assert ev.ask("hana", "DELETE", f"/claims/{made}", expect=200).json()["type"] == "claim"
    ev.ask("hana", "GET", f"/cases/{made}", expect=404)
    ev.ask("rania", "POST", f"/claims/{made}:restore", expect=404)
    ev.ask("hana", "POST", "/claims/case-that-never-was:restore", expect=404)
    assert ev.post("hana", f"/claims/{made}:restore")["id"] == made
    ev.post("hana", f"/cases/{made}:decide", {"what": "accept"})
    assert ev.ask("hana", "DELETE", f"/claims/{made}", expect=409).json()["code"] == "is_record"
    # The audit is for good and read by people without figures: neither the statement nor a finding is in it.
    audit = json.dumps(all_rows("SELECT * FROM di.audit WHERE object_type IN ('claim','case')"), default=str)
    assert PLAIN["text"] not in audit and "10.0%" not in audit


def test_a_claim_is_cut_for_a_reader_outside_its_figure(ev):
    made = ev.post("rania", "/claims", {"text": "Free cash is above AED 1 million", "where": "Board", "kpi": "FREE_CASH"},
                   expect=201)["id"]
    full = ev.get("rania", f"/cases/{made}")
    assert "AED" in full["assertions"][0]["text"]
    cut = ev.ask("nadia", "GET", f"/cases/{made}")
    assert cut.status_code == 404                                   # no Evidence part at all
    omar = ev.ask("omar", "GET", f"/cases/{made}", expect=200).json()
    assert omar["assertions"] == full["assertions"]                 # View on cash at the group
    ev.ask("karim", "GET", f"/cases/{made}", expect=404)


def test_a_failed_job_says_so_and_can_be_run_again(ev):
    from app.jobs import claim
    from app.worker import handle

    class Broken(FakeModels):
        def structured(self, schema, system, payload):
            from app.errors import ServiceError

            raise ServiceError("invalid_model_output", "bad", 502)

    made = ev.post("hana", "/claims", HARD, expect=201)["id"]
    handle(claim(), Broken())
    failed = ev.get("hana", f"/cases/{made}")
    assert failed["state"] == "failed" and "Check it again" in failed["summary"]
    assert ev.post("hana", f"/cases/{made}:rerun")["state"] == "checking"
    drain(Liar())
    assert ev.get("hana", f"/cases/{made}")["verdict"] == "supported"
