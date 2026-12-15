"""Claim checking: code decides every verdict from compiler figures, attribution adds up to
the change it explains, and a verdict can be re-tested on every load without a model."""

from decimal import Decimal

import pytest

from app.claims import CAUSATION_CAVEAT, classify_share, combine, correlation, holds
from app.db import publication
from app.jobs import claim, get_job
from app.semantic_model import measure_value
from app.worker import handle
from tests.fakes import FakeModels, InventingModel

P = "/api/v1"
TT = {"project": ["Treppan Tower"]}


def check(client, statement, mode="claim", model=None):
    conversation = client.post(P + "/conversations",
                               json={"assistant_type": "analytics"}).json()["id"]
    accepted = client.post(f"{P}/conversations/{conversation}/messages",
                           json={"question": statement, "filters": {}, "mode": mode})
    assert accepted.status_code == 202, accepted.text
    job = claim()
    handle(job, model or FakeModels())
    row = get_job(job["id"])
    assert row["status"] == "succeeded", row["error"]
    return row["result"]


def close(a, b, places=2):
    return abs(Decimal(str(a)) - Decimal(str(b))) <= Decimal(10) ** -places


# -- verdict logic, no database ------------------------------------------------------------

def test_the_whole_claim_takes_the_verdicts_of_its_parts():
    assert combine(["supported", "supported"]) == "supported"
    assert combine(["contradicted"]) == "contradicted"
    assert combine(["supported", "contradicted"]) == "partly_supported"
    assert combine(["supported", "inconclusive"]) == "partly_supported"
    assert combine(["contradicted", "inconclusive"]) == "contradicted"
    assert combine(["not_testable", "supported"]) == "supported"
    assert combine(["not_testable"]) == "not_testable"
    assert combine(["explained"]) == "explained"


def test_a_driver_is_judged_by_its_share_of_the_change():
    assert classify_share(0.62, largest=True) == "supported"
    assert classify_share(0.25, largest=False) == "partly_supported"
    assert classify_share(0.12, largest=True) == "partly_supported"  # the largest, if small
    assert classify_share(0.12, largest=False) == "contradicted"
    assert classify_share(-0.3, largest=False) == "contradicted"  # it moved the other way
    assert classify_share(None, largest=False) == "inconclusive"


def test_thresholds_and_correlation():
    assert holds(90.0, "ge", 90, "%") and not holds(89.9, "ge", 90, "%")
    assert holds(90.4, "eq", 90, "%") and not holds(91, "eq", 90, "%")
    assert holds(-1, "lt", 0, "AED")
    assert correlation([1, 2, 3, 4, 5], [2, 4, 6, 8, 10]) == pytest.approx(1)
    assert correlation([1, 2, 3, 4, 5], [5, 4, 3, 2, 1]) == pytest.approx(-1)
    assert correlation([1, 2, 3], [1, 2, 3]) is None  # too few points to say anything


# -- claims on the ledger ------------------------------------------------------------------

def test_a_level_claim_uses_the_compiler_figure_and_flips_across_loads(client, loads):
    result = check(client, "Treppan Tower collected at least 90% of its October instalments")
    assert result["type"] == "claim" and result["route_label"] == \
        "Claim checked against the ledger"
    verdict = result["claim"]
    assert verdict["verdict"] == "supported"
    part = verdict["assertions"][0]
    expected, _ = measure_value(publication(), "COLLECTIONS_VS_PLAN", TT, period="2026-10")
    assert close(part["figures"][0]["value"], expected, 1)
    assert part["figures"][1] == {"label": "Claimed", "value": 90.0, "unit": "%",
                                  "role": "claimed"}
    assert result["requests"] and result["datasets"]
    assert result["narrative"]["headline"]
    # The planted case: October crosses 90% only on the third load.
    loads_seen = client.post(P + "/claims/recheck",
                             json={"plan": result["claim_plan"], "filters": {}})
    assert loads_seen.status_code == 200, loads_seen.text
    verdicts = [load["verdict"] for load in loads_seen.json()["loads"]]
    assert verdicts == ["contradicted", "contradicted", "supported"]


def test_only_hospitality_lost_money_in_the_fourth_quarter(client):
    result = check(client, "Only Hospitality lost money in Q4")
    parts = result["claim"]["assertions"]
    assert [p["kind"] for p in parts] == ["level", "rank"]
    assert [p["verdict"] for p in parts] == ["supported", "supported"]
    assert result["claim"]["verdict"] == "supported"
    assert any(c["data"]["request"]["group_by"] == ["business"] for c in result["charts"])


def test_a_segment_cause_is_measured_by_its_share_of_the_change(client):
    result = check(client, "October collections fell because of Treppan Tower")
    change, cause = result["claim"]["assertions"]
    assert change["kind"] == "change" and cause["kind"] == "cause"
    by_project = next(d for d in cause["drivers"] if d["dimension"] == "project")
    assert by_project["method"] == "ratio" and by_project["unit"] == "pp"
    # Contributions add up to the change in the percentage, computed from its sums.
    assert close(sum(r["contribution"] for r in by_project["rows"]),
                 by_project["total_change"], 6)
    claimed = [r for r in by_project["rows"] if r.get("claimed")]
    assert len(claimed) == 1 and claimed[0]["member"] == "Treppan Tower"
    expected = classify_share(claimed[0]["share"], by_project["rows"][0]["member"] ==
                              "Treppan Tower" and claimed[0]["share"] > 0)
    if change["verdict"] == "contradicted":
        assert result["claim"]["verdict"] == "contradicted"  # the premise does not hold
    elif change["verdict"] == "supported":
        assert cause["verdict"] == expected
    identity = cause["identity"]
    assert [t["measure"] for t in identity["terms"]] == ["COLLECTIONS_ACTUAL",
                                                          "COLLECTIONS_PLAN"]
    assert close(sum(t["contribution"] for t in identity["terms"]),
                 identity["total_change"], 6)
    assert CAUSATION_CAVEAT in result["claim"]["caveats"]


def test_a_measure_cause_uses_the_accounting_identity(client):
    result = check(client, "Net cash fell in October because payments rose")
    part = result["claim"]["assertions"][0]
    terms = {t["measure"]: t for t in part["identity"]["terms"]}
    assert set(terms) == {"CASH_RECEIPTS", "CASH_PAYMENTS"}  # exact: no residual
    pub = publication()
    now, _ = measure_value(pub, "NET_CASH_MOVEMENT", period="2026-10")
    then, _ = measure_value(pub, "NET_CASH_MOVEMENT", period="2026-09")
    assert close(part["identity"]["total_change"], Decimal(str(now)) - Decimal(str(then)), 2)
    assert terms["CASH_PAYMENTS"].get("claimed") is True
    payments_rose = terms["CASH_PAYMENTS"]["change"] > 0
    net_fell = Decimal(str(now)) < Decimal(str(then))
    if not net_fell or not payments_rose:
        assert part["verdict"] == "contradicted"


def test_why_questions_are_explained_by_where_the_change_sits(client):
    result = check(client, "Why did revenue change in October? It moved because of something",
                   mode="ask")  # routed by the model, not the toggle
    part = result["claim"]["assertions"][0]
    assert part["verdict"] == "explained" and result["claim"]["verdict"] == "explained"
    split = part["drivers"][0]
    assert split["dimension"] == "business" and split["method"] == "difference"
    assert close(sum(r["contribution"] for r in split["rows"]), split["total_change"], 2)


def test_what_the_catalogue_cannot_express_is_marked_not_testable(client):
    result = check(client, "Cash sits mostly with one vendor")
    part = result["claim"]["assertions"][0]
    assert part["verdict"] == "not_testable" and "vendor" in part["finding"]
    assert result["claim"]["verdict"] == "not_testable"


def test_an_untestable_claim_needs_no_further_model_call(client):
    model = FakeModels()
    result = check(client, "Buyers' mood is improving", model=model)
    assert result["claim"]["verdict"] == "not_testable"
    assert result["claim"]["reason"].startswith("The ledger does not record")
    assert model.calls == 1  # the claim plan only: the toggle skips the router


def test_an_ungrounded_explanation_falls_back_to_the_code_findings(client):
    result = check(client, "Treppan Tower collected at least 90% of its October instalments",
                   model=InventingModel())
    narrative = result["narrative"]
    assert narrative["headline"].startswith("Supported")
    assert narrative["paragraphs"] == [a["finding"] for a in result["claim"]["assertions"]]


def test_recheck_refuses_an_empty_plan(client):
    response = client.post(P + "/claims/recheck", json={
        "plan": {"claim": "Nothing", "testable": False, "assertions": []}})
    assert response.status_code == 422


def test_a_false_premise_decides_a_causal_claim(monkeypatch):
    from app.claims import ClaimPlan, Evaluator

    plan = ClaimPlan.model_validate({"claim": "X fell because of Y", "testable": True,
                                     "assertions": [
                                         {"text": "X fell", "kind": "change", "measure": "M"},
                                         {"text": "Y rose", "kind": "change", "measure": "Y"},
                                         {"text": "Y drove X", "kind": "cause", "measure": "M"}]})
    outcomes = iter(["contradicted", "supported", "inconclusive"])
    evaluator = Evaluator.__new__(Evaluator)
    evaluator.states, evaluator.pub = {}, {"as_of": "2026-11-17", "id": "p"}
    monkeypatch.setattr(Evaluator, "assertion", lambda self, item, i: {
        "id": i, "text": item.text, "kind": item.kind, "measures": [item.measure],
        "verdict": next(outcomes)})
    evaluation = evaluator.evaluate(plan)
    assert evaluation["verdict"] == "contradicted"
    assert "did not happen as stated" in evaluation["caveats"][0]


def test_shares_of_an_offset_change_are_withheld_from_the_narrative():
    from app.claims import evidence_tables

    split = {"dimension_label": "Business", "unit": "AED", "rows": [
        {"member": "A", "contribution": 900.0, "share": 90.0},
        {"member": "B", "contribution": -890.0, "share": -89.0}]}
    evaluation = {"assertions": [{"text": "why", "verdict_label": "Explained", "strength": None,
                                  "finding": "f", "figures": [], "drivers": [split],
                                  "identity": None, "comovement": None}]}
    rows = evidence_tables(evaluation)[-1]["rows"]
    assert [r["share_of_change"] for r in rows] == [None, None]
    assert [r["value"] for r in rows] == [900.0, -890.0]
