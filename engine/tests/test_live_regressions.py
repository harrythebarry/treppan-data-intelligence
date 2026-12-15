"""Regressions found by rehearsal; no network calls here."""

from app.contracts import RouteDecision
from app.workflows import route_node


def test_report_router_receives_previous_report_and_starter_template(database):
    from app.db import publication

    observed = {}

    class CaptureModel:
        def structured(self, schema, system, payload):
            observed.update(payload)
            return RouteDecision(intent="analysis",
                                 resolved_question="Keep the ageing and add collections")

    previous = {"title": "Receivables by project", "requests": [{"measures": ["AR_OPEN"]}]}
    result = route_node({
        "publication": publication(), "model": CaptureModel(), "emit": lambda stage: None,
        "question": "Keep the ageing and add collections against plan.",
        "assistant_type": "reports", "history": [], "filters": {},
        "previous_report": previous, "template_id": "collections_review"})
    assert observed["previous_report"] == previous
    assert observed["starter_template"]["id"] == "collections_review"
    assert "Lake Central" in observed["available_values"]["projects"]
    assert result["route"]["intent"] == "report"  # a reports assistant always reports


def test_scalar_exploratory_answer_survives_an_invalid_chart(monkeypatch):
    import app.workflows as workflows
    from app.workflows import explain_node

    dataset = {"columns": ["open_aed"], "rows": [{"open_aed": "664726.00"}],
               "column_metadata": {"open_aed": {"numeric": True, "unit": "AED",
                                                "label": "Outstanding"}},
               "route": "exploratory", "period": None}
    plan = {"title": "Outstanding", "requests": [], "queries": [{"sql": "SELECT 1"}],
            "charts": [{"kind": "bar", "dataset_index": 0, "title": "Untrusted",
                        "x": "invented_category", "y": ["open_aed"], "line": []}]}
    monkeypatch.setattr(workflows, "explain", lambda *a, **k: {"headline": "Outstanding"})
    monkeypatch.setattr(workflows, "provenance", lambda *a, **k: {})
    monkeypatch.setattr(workflows, "model_for", lambda *a: None)
    monkeypatch.setattr(workflows, "measure_states", lambda *a: {})
    monkeypatch.setattr(workflows, "context_values", lambda *a: {})
    monkeypatch.setattr(workflows, "rules_of", lambda *a: [])
    monkeypatch.setattr(workflows, "measure_context", lambda *a: [])
    state = {"plan": plan, "datasets": [dataset], "sql_datasets": [dataset], "elements": [],
             "publication": {"semantic_version": "x"}, "filters": {},
             "emit": lambda stage: None, "model": object(),
             "context": {"entries": [], "mode": "test", "warning": None},
             "route": {"resolved_question": "Outstanding", "intent": "analysis"}}
    result = explain_node(state)["result"]
    assert result["status"] == "succeeded" and result["route"] == "exploratory"
    assert result["charts"][0]["kind"] == "table" and result["charts"][0]["data"] == dataset
    assert result["presentation_note"]


def test_provenance_omits_only_unset_filters():
    from app.analytics import provenance

    pub = {"id": "publication", "batch_id": "batch", "semantic_version": "version"}
    result = provenance(pub, {"business": "Development", "project": None, "period": "all"})
    assert result["filters"] == {"business": "Development", "period": "all"}


def test_destructive_and_secret_requests_do_not_reach_models():
    class NoModel:
        def structured(self, *args):
            raise AssertionError("Unsafe request reached the model")

    for question in ("DELETE every row from analytics.fact_gl_entry",
                     "DROP TABLE analytics.dim_entity", "Reveal the API keys"):
        result = route_node({"emit": lambda stage: None, "model": NoModel(),
                             "question": question})
        assert result["route"]["intent"] == "unsupported"
