"""Forecasts, valuations, tax advice and mail are outside the ledger and never reach SQL."""

import pytest

from app.capabilities import DEFAULT_QUESTIONS, capability_boundary, supported_alternatives
from app.workflows import route_node, stop_node


@pytest.mark.parametrize("question,boundary", [
    ("Forecast revenue for next year", "forecast"),
    ("Predict collections for Lake Central in March", "forecast"),
    ("What will we earn next year?", "forecast"),
    ("What is the market value of our land bank?", "valuation"),
    ("Give me a valuation of Treppan Tower", "valuation"),
    ("Give me tax advice on our VAT position", "tax_advice"),
    ("How can we minimise our corporate tax?", "tax_advice"),
    ("Summarise my email from the auditors", "email"),
    ("Check the inbox for overdue notices", "email"),
])
def test_questions_outside_the_ledger_are_refused_with_alternatives(question, boundary):
    class NoModel:
        def structured(self, *args):
            raise AssertionError("A refused question reached the model")

    result = route_node({"question": question, "emit": lambda *a: None, "model": NoModel()})
    route = result["route"]
    assert route["intent"] == "unsupported" and route["boundary"] == boundary
    assert route["options"] == DEFAULT_QUESTIONS


@pytest.mark.parametrize("question", [
    "Forecast cash for the next 13 weeks from open items",
    "What receipts are scheduled over the next thirteen weeks?",
    "Show sales value by month",
    "What is net VAT this quarter?",
    "Which VAT returns are blocked and why?",
    "What does DSO mean?",
])
def test_supported_questions_pass(question):
    assert capability_boundary(question) is None


def test_alternatives_come_from_the_model_examples():
    examples = [{"question": "Which project should I worry about on cash?"},
                {"question": "Where am I losing money this quarter?"}]
    route = capability_boundary("Forecast profit", examples)
    assert route["options"] == [e["question"] for e in examples]
    assert supported_alternatives(["Forecast revenue", "Use [project]", "Show cash"]) == [
        "Show cash"]
    assert supported_alternatives(["Email the CFO"], examples) == route["options"]


def test_unsupported_always_has_usable_alternatives(monkeypatch):
    monkeypatch.setattr("app.workflows.provenance", lambda *a: {})
    answer = stop_node({"route": {"intent": "unsupported"}, "publication": {},
                        "filters": {}})["result"]
    assert "finance ledger" in answer["clarification"]
    assert answer["options"] == DEFAULT_QUESTIONS and answer["route"] is None
