"""A clarification is a saved draft turn, not a prerequisite completed revision."""

from sqlalchemy import text

from app.contracts import RouteDecision
from app.db import engine
from app.jobs import claim
from app.worker import handle
from tests.fakes import FakeModels


class ClarifyingReport(FakeModels):
    def route(self, payload):
        if not payload["history"]:
            return RouteDecision(intent="clarify", resolved_question=payload["question"],
                                 clarification="Which figure should the report compare?",
                                 options=["Compare receivables", "Compare collections"])
        assert payload["history"][0]["question"] == "Compare Development and Hospitality"
        assert "Which figure" in payload["history"][0]["answer"]
        return RouteDecision(intent="report", resolved_question="Receivables by business")


def test_clarification_can_continue_to_first_report_and_revision(client):
    start = client.post("/api/v1/reports",
                        json={"question": "Compare Development and Hospitality"})
    report_id = start.json()["resources"]["report_id"]
    handle(claim(), ClarifyingReport())
    draft = client.get(f"/api/v1/reports/{report_id}").json()
    assert draft["latest_revision"] is None
    assert draft["turns"][0]["result"]["options"] == ["Compare receivables",
                                                      "Compare collections"]
    path = f"/api/v1/reports/{report_id}/revisions"
    followup = client.post(path, json={"question": "Compare receivables"},
                           headers={"Idempotency-Key": "clarification-reply"})
    assert followup.status_code == 202
    assert client.post(path, json={"question": "Compare receivables"},
                       headers={"Idempotency-Key": "clarification-reply"}).json() == \
        followup.json()
    assert client.post(path, json={"question": "Another edit"}).status_code == 409
    handle(claim(), ClarifyingReport())
    complete = client.get(f"/api/v1/reports/{report_id}").json()
    assert complete["latest_revision"]["revision"] == 1
    assert complete["latest_revision"]["template_id"] == "custom"
    assert len(complete["turns"]) == 2 and complete["turns"][1]["status"] == "succeeded"
    assert client.post(path, json={"question": "Only Development"}).status_code == 202
    handle(claim(), FakeModels())
    assert client.get(f"/api/v1/reports/{report_id}").json()["latest_revision"]["revision"] == 2
    # Export jobs share the resource ID, but are not conversational report turns.
    assert client.post(f"/api/v1/reports/{report_id}/exports", json={}).status_code == 202
    after = client.get(f"/api/v1/reports/{report_id}").json()
    assert len(after["turns"]) == 3 and all(turn["question"] for turn in after["turns"])
    assert after["latest_job"]["status"] == "succeeded"


def test_export_library_only_lists_owned_completed_exports(client):
    with engine().begin() as conn:
        conn.execute(text("""INSERT INTO app.exports(user_id,dashboard_spec,relative_path)
            VALUES('cfo','{"title":"Receivables"}','owned.xlsx'),
                  ('someone-else','{}','other.pdf'),('cfo','{}',NULL)"""))
    files = client.get("/api/v1/exports").json()["exports"]
    assert len(files) == 1 and "relative_path" not in files[0]
    assert (files[0]["title"], files[0]["kind"], files[0]["format"]) == (
        "Receivables", "dashboard", "xlsx")


def test_narrative_sees_sql_predicates_separately_from_empty_page_filters(client):
    from app.ai import narrative_evidence
    from app.db import publication
    from app.query import execute_query

    sql = ("SELECT COUNT(*) AS invoices FROM analytics.v_receivables "
           "WHERE project_name = :project")
    result = execute_query(sql, {"project": "Lake Central"}, publication(), {})
    _, evidence, _ = narrative_evidence([result])
    assert evidence[0]["filters"] == {}
    assert evidence[0]["executed_query"] == {"sql": sql, "parameters": {"project": "Lake Central"}}
