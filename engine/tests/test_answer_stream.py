"""Streaming releases complete grounded sections; it never renders partial JSON."""

import json

import pytest
from sqlalchemy import text

from app.ai import EvidenceFacts, complete_narrative_sections, explain, resolve_narrative
from app.contracts import Narrative
from app.db import engine, one, publication
from app.errors import ServiceError
from app.jobs import claim, event
from app.workflows import run_analysis
from tests.fakes import FakeModels


def test_partial_json_strings_and_evidence_references_stay_hidden():
    incomplete = complete_narrative_sections(
        '{"headline":"Receivables","paragraphs":["Customers owe {{D0_R0_AR_OP')
    assert incomplete.headline == "Receivables" and incomplete.paragraphs == []
    complete = complete_narrative_sections(
        '{"headline":"Receivables","paragraphs":["Customers owe {{D0_R0_AR_OPEN}}.","Next unf')
    facts = EvidenceFacts()
    facts.add("D0_R0_AR_OPEN", "30260990.92", {"unit": "AED", "format": "money"})
    answer = resolve_narrative(complete, facts)
    assert answer["paragraphs"] == ["Customers owe AED 30,260,991."]
    assert "{{" not in json.dumps(answer)


def test_streaming_rejects_unbound_figures_before_emission():
    class BadStream:
        def stream_narrative(self, system, payload, callback):
            callback(Narrative(headline="Receivables", paragraphs=["Customers owe 999."]))

    seen = []
    with pytest.raises(ServiceError):
        explain(BadStream(), "Receivables", [], {}, on_chunk=seen.append)
    assert seen == []


def test_greetings_use_conversation_without_generating_sql(client):
    stages = []
    result = run_analysis("Hello!", "analytics", publication(), {}, None, FakeModels(),
                          lambda stage, detail=None: stages.append(stage))
    assert result["type"] == "conversation" and result["route"] is None
    assert "planning_query" not in stages and "executing_query" not in stages
    assert one("SELECT COUNT(*) AS n FROM ops.queries")["n"] == 0


def test_answer_events_are_owned_and_stale_attempts_are_not_replayed(client):
    conv = client.post("/api/v1/conversations", json={"assistant_type": "analytics"}).json()["id"]
    accepted = client.post(f"/api/v1/conversations/{conv}/messages",
                           json={"question": "Cash balance"}).json()
    job = claim()
    event(job["id"], "answer_chunk", {"attempt": 0, "narrative": {"headline": "OLD ATTEMPT"}})
    event(job["id"], "answer_chunk",
          {"attempt": job["attempts"], "narrative": {"headline": "CURRENT ANSWER"}})
    with engine().begin() as conn:
        conn.execute(text("UPDATE ops.jobs SET status='succeeded' WHERE id=:id"),
                     {"id": job["id"]})
    response = client.get(f"/api/v1/jobs/{accepted['job_id']}/events")
    assert "event: answer" in response.text and "CURRENT ANSWER" in response.text
    assert "OLD ATTEMPT" not in response.text and "event: done" in response.text
    other = client.get(f"/api/v1/jobs/{accepted['job_id']}/events",
                       headers={"X-Syncra-Persona": "hospitality_head"})
    assert other.status_code == 404
