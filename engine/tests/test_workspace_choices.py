"""Clarification choices come from the data; deleting a chat fences its running work."""

from uuid import uuid4

from sqlalchemy import text

from app.analytics import filter_options
from app.choices import clarify, resume_choice
from app.db import engine, one, publication
from app.jobs import claim, finish
from tests.fakes import FakeModels


def test_project_choices_are_real_and_resume_the_original_question(client):
    state = {"question": "Show receivables for a project", "publication": publication(),
             "filters": {"period": "this_quarter"}}
    result = clarify(state, "Which project should I use?", ["Use [project]"])
    projects = filter_options(publication())["projects"]
    assert [c["label"] for c in result["choices"]] == [p["label"] for p in projects]
    assert result["options"] == []
    chosen = result["choices"][0]
    assert chosen["filters"] == {"project": projects[0]["value"]}  # the page filter is the code
    resumed = resume_choice({**state, "question": chosen["reply"],
                             "history": [{"question": state["question"], **result}]})
    assert resumed == {"question": state["question"],
                       "filters": {"period": "this_quarter", "project": projects[0]["value"]}}


def test_business_choices_follow_persona_access(client):
    from app.identity import set_user

    state = {"question": "Show cash by business", "publication": publication(), "filters": {}}
    assert len(clarify(state, "Which business?")["choices"]) == 6
    set_user("hospitality_head")
    try:
        assert [c["label"] for c in clarify(state, "Which business?")["choices"]] == [
            "Hospitality"]
    finally:
        set_user("cfo")


def test_a_choice_that_is_no_longer_valid_does_not_resume(client):
    previous = {"question": "Show receivables", "clarification_context": {},
                "choices": [{"label": "Old project", "reply": "Use project: Old project.",
                             "filters": {"project": "GONE"}}]}
    state = {"question": "Use project: Old project.", "publication": publication(),
             "filters": {}, "history": [previous]}
    assert resume_choice(state) is None


def test_delete_chat_fences_running_job_and_preserves_other_conversations(client):
    first = client.post("/api/v1/conversations", json={"assistant_type": "analytics"}).json()["id"]
    second = client.post("/api/v1/conversations",
                         json={"assistant_type": "analytics"}).json()["id"]
    accepted = client.post(f"/api/v1/conversations/{first}/messages",
                           json={"question": "Cash balance"}).json()
    job = claim()
    assert str(job["id"]) == accepted["job_id"]
    assert client.delete(f"/api/v1/conversations/{first}").json() == {"deleted": True}
    assert finish(job, result={"status": "succeeded"}) is False
    assert client.get(f"/api/v1/conversations/{first}").status_code == 404
    assert client.get(f"/api/v1/conversations/{second}").status_code == 200
    assert client.get(f"/api/v1/jobs/{accepted['job_id']}").status_code == 404
    assert client.delete(f"/api/v1/conversations/{uuid4()}").status_code == 404


def test_delete_does_not_reach_another_persons_chat(client):
    with engine().begin() as conn:
        identifier = conn.execute(text(
            "INSERT INTO app.conversations(user_id,assistant_type) "
            "VALUES ('someone-else','analytics') RETURNING id")).scalar_one()
    assert client.delete(f"/api/v1/conversations/{identifier}").status_code == 404
    assert one("SELECT id FROM app.conversations WHERE id=:i", {"i": identifier})


def test_deleting_chat_preserves_a_saved_reports_query_evidence(client):
    from app.worker import handle

    conv = client.post("/api/v1/conversations", json={"assistant_type": "reports"}).json()["id"]
    accepted = client.post(f"/api/v1/conversations/{conv}/messages",
                           json={"question": "Collections review"}).json()
    handle(claim(), FakeModels())
    result = client.get(f"/api/v1/jobs/{accepted['job_id']}").json()["result"]
    query_id = result["datasets"][0]["query_id"]
    assert client.delete(f"/api/v1/conversations/{conv}").status_code == 200
    assert client.get(f"/api/v1/reports/{result['report_id']}").status_code == 200
    assert client.get(f"/api/v1/queries/{query_id}").status_code == 200


def test_delete_serializes_with_a_chat_report_being_saved(client):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event

    entered, release = Event(), Event()
    conv = client.post("/api/v1/conversations", json={"assistant_type": "reports"}).json()["id"]
    client.post(f"/api/v1/conversations/{conv}/messages", json={"question": "Cash"})
    job = claim()

    def persist(conn, result):
        entered.set()
        assert release.wait(5)
        conn.execute(text("INSERT INTO app.reports(user_id,title,conversation_id) "
                          "VALUES ('cfo','Concurrent saved report',:c)"), {"c": conv})
        return result

    with ThreadPoolExecutor(max_workers=2) as pool:
        saving = pool.submit(finish, job, {"status": "succeeded"}, persist=persist)
        assert entered.wait(5)
        deleting = pool.submit(client.delete, f"/api/v1/conversations/{conv}")
        release.set()
        assert saving.result(timeout=10)
        assert deleting.result(timeout=10).status_code == 200
    saved = one("SELECT conversation_id FROM app.reports WHERE title='Concurrent saved report'")
    assert saved and saved["conversation_id"] is None
