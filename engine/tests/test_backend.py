"""Engine mechanics on finance: jobs, idempotency, leases, history, reports, boundaries."""

from uuid import uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.db import engine, publication
from app.jobs import claim, finish, get_job
from app.worker import handle
from tests.fakes import FakeModels

P = "/api/v1"


def complete(client, accepted, model=None):
    job = claim()
    assert str(job["id"]) == accepted["job_id"]
    handle(job, model or FakeModels())
    result = client.get(accepted["status_url"]).json()
    assert result["status"] == "succeeded", result.get("error")
    return result["result"]


def test_reader_cannot_reach_base_tables_or_application_data(database):
    for sql in ["SELECT * FROM analytics.fact_ar_invoice", "SELECT * FROM app.messages",
                "INSERT INTO analytics.dim_entity(entity) VALUES('x')"]:
        with pytest.raises(DBAPIError):
            with engine("reader").begin() as conn:
                conn.execute(text(sql))


def test_pgvector_indexing_and_retrieval_are_versioned(client):
    from app.semantics import embed_context, retrieve

    model = FakeModels()
    assert embed_context(model)["embedded_entries"] > 0
    assert embed_context(model)["embedded_entries"] == 0
    result = retrieve("receivables overdue by project", publication(), model)
    assert result["mode"] == "pgvector_plus_keyword"
    ids = {e["id"] for e in result["entries"]}
    assert {"rule.flows_and_balances", "rule.evidence", "metric.AR_OVERDUE"} <= ids


def test_vectors_of_another_size_sit_beside_the_first(client):
    import hashlib

    from app.semantics import embed_context, retrieve

    class LocalModels(FakeModels):
        """A smaller, local embedding model, as Ollama serves."""
        embedding_model_id = "test-local:1024"
        embedding_dimensions = 1024

        def embed_documents(self, texts):
            hot = [int(hashlib.sha256(t.encode()).hexdigest(), 16) % 1024 for t in texts]
            return [[1.0 if i == h else 0.0 for i in range(1024)] for h in hot]

    embed_context(FakeModels())
    local = LocalModels()
    assert embed_context(local)["dimensions"] == 1024
    for model in (FakeModels(), local):
        result = retrieve("receivables overdue by project", publication(), model)
        assert result["mode"] == "pgvector_plus_keyword" and result["warning"] is None


class ParaphraseModels(FakeModels):
    """Puts a paraphrase beside its metric, as a real embedding model would; keyword search
    shares no word with it."""
    embedding_model_id = "test-paraphrase:3072"
    PARAPHRASE = "buyers take to pay"

    @staticmethod
    def vector(title):
        import hashlib

        vector = [0.0] * 3072
        vector[0 if title == "Days sales outstanding"
               else 1 + int(hashlib.sha256(title.encode()).hexdigest(), 16) % 3071] = 1.0
        return vector

    def embed_documents(self, texts):
        self.usage["embedding_calls"] += 1
        return [self.vector(t.split("\n")[0]) for t in texts]

    def embed_query(self, question):
        self.usage["embedding_calls"] += 1
        return self.vector("Days sales outstanding" if self.PARAPHRASE in question.lower()
                           else question)


def test_the_nearest_entry_leads_the_context(client):
    from app.semantics import embed_context, retrieve

    model = ParaphraseModels()
    embed_context(model)
    result = retrieve("How long do buyers take to pay us?", publication(), model)
    assert result["mode"] == "pgvector_plus_keyword"
    assert result["matched"][0]["id"] == result["entries"][0]["id"] == "metric.DSO"
    assert "score" not in result["entries"][0]
    assert {"rule.evidence", "metric.AR_OVERDUE"} <= {e["id"] for e in result["entries"]}
    # Without vectors, keyword rows that match nothing fill the context but are not matches.
    unmatched = retrieve("zzqx wvvy", publication())
    assert unmatched["matched"] == [] and unmatched["mode"] == "keyword_and_exact"
    assert "rule.evidence" in {e["id"] for e in unmatched["entries"]}


def test_the_planner_and_dashboard_drafter_get_the_nearest_entries(client):
    from app.semantics import embed_context

    model = ParaphraseModels()
    embed_context(model)
    conv = client.post(P + "/conversations", json={"assistant_type": "analytics"}).json()
    complete(client, client.post(f"{P}/conversations/{conv['id']}/messages", json={
        "question": "How long do buyers take to pay us?"}).json(), model)
    plan = next(p for s, p in model.payloads if "closest_context" in p and "question" in p)
    assert plan["closest_context"][0] == {
        "id": "metric.DSO", "kind": "metric", "title": "Days sales outstanding"}

    model = ParaphraseModels()
    accepted = client.post(P + "/dashboards", json={
        "instruction": "Receivables, and how long buyers take to pay"})
    assert accepted.status_code == 202, accepted.text
    job = claim()
    handle(job, model)
    result = get_job(job["id"])["result"]
    draft = next(p for s, p in model.payloads if "instruction" in p)
    assert draft["closest_context"][0]["id"] == "metric.DSO"
    assert result["context"]["mode"] == "pgvector_plus_keyword"
    assert result["context"]["entry_ids"][0] == "metric.DSO"
    assert result["model_usage"]["embedding_calls"] == 1


def test_chat_followup_and_idempotency(client):
    conv = client.post(P + "/conversations", json={"assistant_type": "analytics"}).json()
    url = f"{P}/conversations/{conv['id']}/messages"
    body = {"question": "What are receivables outstanding?"}
    first = client.post(url, json=body, headers={"Idempotency-Key": "chat-one"})
    assert first.status_code == 202
    duplicate = client.post(url, json=body, headers={"Idempotency-Key": "chat-one"})
    assert duplicate.json()["job_id"] == first.json()["job_id"]
    assert client.post(url, json={"question": "Different"},
                       headers={"Idempotency-Key": "chat-one"}).status_code == 409
    answer = complete(client, first.json())
    assert answer["route"] == "certified"
    model = FakeModels()
    followup = complete(client, client.post(url, json={
        "question": "Now receivables for Lake Central", "filters": {"period": "this_month"}
    }).json(), model)
    history = next(p for s, p in model.payloads if p.get("history"))["history"]
    assert history[0]["question"] == body["question"] and history[0]["route"] == "certified"
    assert followup["requests"][0]["filters"] == {"project": ["Lake Central"]}
    messages = client.get(f"{P}/conversations/{conv['id']}").json()["messages"]
    assert len(messages) == 2 and all(m["response"] for m in messages)
    assert "event: done" in client.get(first.json()["events_url"]).text


def test_report_revisions_and_exports(client):
    templates = client.get(P + "/report-templates").json()["templates"]
    assert [t["id"] for t in templates] == ["monthly_finance_pack", "collections_review",
                                             "project_cash_exposure"]
    accepted = client.post(P + "/reports", json={
        "question": "Collections review for Development", "template_id": "collections_review",
        "filters": {"business": "Development"}}).json()
    report = complete(client, accepted)
    assert report["type"] == "report" and report["route"] == "composed"
    assert {c["kind"] for c in report["charts"]} == {"stacked_bar", "combo"}
    second = client.post(f"{P}/reports/{report['report_id']}/revisions",
                         json={"question": "Keep this and change the layout"}).json()
    revision = complete(client, second)
    assert revision["revision"] == 2
    assert revision["provenance"]["filters"]["business"] == "Development"
    for fmt, magic in (("pdf", b"%PDF"), ("xlsx", b"PK")):
        exported = complete(client, client.post(f"{P}/reports/{report['report_id']}/exports",
                                                json={"format": fmt}).json())
        response = client.get(exported["download_url"])
        assert response.status_code == 200 and response.content.startswith(magic)
        assert "Revision_2_" in response.headers["content-disposition"]
    assert client.get(f"{P}/exports/{uuid4()}/download").status_code == 404
    library = client.get(P + "/exports").json()["exports"]
    assert {e["format"] for e in library} == {"pdf", "xlsx"}
    assert client.post(P + "/reports", json={"question": "x", "template_id": "buyer_portfolio"}
                       ).status_code == 422


def test_report_assistant_creates_saved_report(client):
    conv = client.post(P + "/conversations", json={"assistant_type": "reports"}).json()
    accepted = client.post(f"{P}/conversations/{conv['id']}/messages",
                           json={"question": "Create a collections report"}).json()
    result = complete(client, accepted)
    assert result["type"] == "report" and result["report_id"]
    assert client.get(P + "/reports/" + result["report_id"]).status_code == 200


def test_expired_lease_is_reclaimed_and_old_worker_is_fenced(client):
    accepted = client.post(P + "/briefs/daily", json={"regenerate": True}).json()
    first = claim()
    assert str(first["id"]) == accepted["job_id"]
    with engine("admin").begin() as conn:
        conn.execute(text("UPDATE ops.jobs SET lease_until=now()-interval '1 second' "
                          "WHERE id=:id"), {"id": first["id"]})
    second = claim()
    assert second["lease_token"] != first["lease_token"]
    assert not finish(first, result={"status": "succeeded", "from": "stale"})
    assert finish(second, result={"status": "succeeded", "from": "current"})
    assert get_job(first["id"])["result"]["from"] == "current"


def test_failed_dashboard_job_can_be_retried_once_nothing_later_exists(client):
    accepted = client.post(P + "/dashboards", json={"instruction": "Receivables"}).json()
    job = claim()
    finish(job, error={"code": "model_timeout", "message": "slow"})
    retried = client.post(f"{P}/jobs/{accepted['job_id']}/retry")
    assert retried.status_code == 202 and retried.json()["status"] == "queued"
    handle(claim(), FakeModels())
    assert get_job(job["id"])["status"] == "succeeded"
    assert client.post(f"{P}/jobs/{accepted['job_id']}/retry").status_code == 409


def test_invalid_input_and_origin_are_rejected(client):
    assert client.post(P + "/conversations", json={"assistant_type": "admin"}).status_code == 422
    assert client.post(P + "/conversations", json={"assistant_type": "analytics",
                                                   "user_id": "someone"}).status_code == 422
    assert client.post(P + "/conversations", json={"assistant_type": "analytics"},
                       headers={"Origin": "https://untrusted.invalid"}).status_code == 403
    assert client.get(P + "/health/live", headers={"Host": "untrusted.invalid"}).status_code == 400
    assert client.post(P + "/conversations", content=b"x" * 140000).status_code == 413
    assert client.get(P + "/me", headers={"X-Syncra-Persona": "nobody"}).status_code == 400


def test_foreign_conversation_is_not_accessible(client):
    identifier = uuid4()
    with engine().begin() as conn:
        conn.execute(text("INSERT INTO app.conversations(id,user_id,assistant_type) "
                          "VALUES(:id,'someone-else','analytics')"), {"id": identifier})
    assert client.get(f"{P}/conversations/{identifier}").status_code == 404
    assert client.post(f"{P}/conversations/{identifier}/messages",
                       json={"question": "Read this history"}).status_code == 404


def test_jobs_belong_to_the_person_who_submitted_them(client):
    accepted = client.post(P + "/dashboards", json={"instruction": "Receivables"}).json()
    other = {"X-Syncra-Persona": "hospitality_head"}
    assert client.get(accepted["status_url"], headers=other).status_code == 404
    job = claim()
    assert job["user_id"] == "cfo"


def test_profile_names_the_organisation_and_persona(client):
    profile = client.get(P + "/profile", headers={"X-Syncra-Persona": "collections_lead"}).json()
    assert profile["organization"] == "Fakhruddin Properties"
    assert profile["access_mode"] == "local_personas"
    assert profile["persona"]["id"] == "collections_lead"


def test_local_frontend_origins_are_explicitly_allowed(client):
    for origin in ("http://localhost:5195", "http://127.0.0.1:5195"):
        response = client.options(P + "/health/ready", headers={
            "Origin": origin, "Access-Control-Request-Method": "GET"})
        assert response.status_code == 200
        assert response.headers["access-control-allow-origin"] == origin
    response = client.options(P + "/health/ready", headers={
        "Origin": "https://unrelated.example", "Access-Control-Request-Method": "GET"})
    assert response.status_code == 400
