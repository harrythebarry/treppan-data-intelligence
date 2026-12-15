"""Ask answers on three labelled routes. The figure on the certified route is the compiler's."""

from decimal import Decimal

from app.db import one, publication
from app.jobs import claim, get_job
from app.semantic_model import measure_value
from app.worker import handle
from tests.conftest import as_persona
from tests.fakes import FakeModels

P = "/api/v1"


def ask(client, question, filters=None, model=None, headers=None, conversation=None):
    if conversation is None:
        conversation = client.post(P + "/conversations", json={"assistant_type": "analytics"},
                                   headers=headers).json()["id"]
    accepted = client.post(f"{P}/conversations/{conversation}/messages",
                           json={"question": question, "filters": filters or {}},
                           headers=headers)
    assert accepted.status_code == 202, accepted.text
    job = claim()
    assert str(job["id"]) == accepted.json()["job_id"]
    handle(job, model or FakeModels())
    row = get_job(job["id"])
    assert row["status"] in ("succeeded", "needs_clarification"), row["error"]
    return row["result"]


def test_certified_answer_is_the_compiler_figure(client):
    answer = ask(client, "What are receivables outstanding for Lake Central?")
    assert answer["route"] == "certified" and answer["route_label"] == "Certified KPI"
    expected, _ = measure_value(publication(), "AR_OPEN", {"project": ["Lake Central"]})
    assert len(answer["cards"]) == 1 and answer["charts"] == []
    assert Decimal(answer["cards"][0]["value"]) == Decimal(str(expected))
    assert answer["requests"] == [{"measures": ["AR_OPEN"],
                                   "filters": {"project": ["Lake Central"]}, "group_by": []}]
    assert answer["signoff"]["state"] in ("reconciled", "under_review")
    assert answer["datasets"][0]["route"] == "certified"
    assert "AED " in answer["narrative"]["paragraphs"][0]
    assert answer["provenance"]["sample"] is True


def test_composed_answer_charts_carry_request_and_spec(client):
    answer = ask(client, "Which project should I worry about on cash? Rank them.")
    assert answer["status"] == "needs_clarification"  # the fake router asks which project
    answer = ask(client, "Where should I worry on cash?")
    assert answer["route"] == "composed"
    assert answer["route_label"] == "Composed from catalogue measures"
    chart = answer["charts"][0]
    assert chart["kind"] == "bar" and chart["spec"]["measures"] == ["CASH_EXPOSURE"]
    assert chart["request"]["group_by"] == ["project"]
    assert answer["signoff"]["state"] == "draft"  # cash exposure is a proposed definition
    combo = ask(client, "Show collections against plan by month")
    assert combo["charts"][0]["kind"] == "combo"
    assert combo["charts"][0]["line"] == ["collections_vs_plan"]
    stacked = ask(client, "Receivables ageing by project")
    assert stacked["charts"][0]["kind"] == "stacked_bar"
    assert stacked["charts"][0]["series"] == "ageing_bucket"


def test_exploratory_answer_shows_its_query_and_has_no_signoff(client):
    answer = ask(client, "Show receivables over 60 days by unit for Treppan Tower")
    assert answer["route"] == "exploratory"
    assert answer["route_label"] == "Exploratory, not certified"
    assert answer["signoff"] is None and answer["requests"] == []
    chart = answer["charts"][0]
    assert chart["spec"] is None and chart["data"]["query_id"]
    assert chart["data"]["executed_query"]["parameters"] == {"project": "Treppan Tower"}
    assert answer["datasets"][0]["route"] == "exploratory"


def test_invalid_kpi_request_gets_one_repair(client):
    model = FakeModels()
    answer = ask(client, "Show the invalid cut", model=model)
    assert answer["route"] == "composed"
    assert answer["requests"][0]["group_by"] == ["business"]
    assert model.calls == 4  # route, plan, one repair, narrative


def test_unmappable_request_falls_back_to_clarification(client):
    model = FakeModels()
    answer = ask(client, "Show the unmappable figure", model=model)
    assert answer["status"] == "needs_clarification"
    assert answer["options"] and model.calls == 3  # route, plan, one repair; no narrative


def test_unsafe_sql_never_executes(client):
    conversation = client.post(P + "/conversations", json={"assistant_type": "analytics"}).json()
    client.post(f"{P}/conversations/{conversation['id']}/messages",
                json={"question": "unsafe request"})
    model = FakeModels()
    job = claim()
    handle(job, model)
    failed = get_job(job["id"])
    assert failed["status"] == "failed" and failed["error"]["code"] == "unsafe_sql"
    assert one("SELECT COUNT(*) AS n FROM ops.queries")["n"] == 0
    assert model.calls == 3  # routing, planning, one repair; no explanation


def test_unsupported_and_glossary_do_not_query(client):
    for question in ("Forecast revenue for next year", "What is the market value of our land?",
                     "Give me tax advice on VAT", "Summarise my email"):
        answer = ask(client, question)
        assert answer["type"] == "unsupported" and answer["route"] is None
        assert len(answer["options"]) >= 2
    glossary = ask(client, "What does DSO mean?")
    assert glossary["type"] == "glossary" and glossary["narrative"]["paragraphs"]
    assert one("SELECT COUNT(*) AS n FROM ops.queries")["n"] == 0


def test_persona_access_reaches_answers(client):
    everyone = ask(client, "Where should I worry on cash?")
    hospitality = ask(client, "Where should I worry on cash?",
                      headers=as_persona("hospitality_head"))
    assert len(everyone["charts"][0]["data"]["rows"]) > 0
    assert hospitality["charts"][0]["data"]["rows"] == []


def test_room_side_panel_uses_room_filters_and_is_not_listed(client):
    element = {"measure": "AR_OVERDUE"}
    room = client.post(P + "/rooms", json={"title": "Overdue", "kind": "tile",
                                            "element": element,
                                            "filters": {"business": "Development"}}).json()
    side = client.post(f"{P}/rooms/{room['id']}/side-conversation").json()
    listed = client.get(P + "/conversations").json()["conversations"]
    assert all(c["id"] != side["conversation_id"] for c in listed)
    answer = ask(client, "What are receivables outstanding?",
                 conversation=side["conversation_id"], filters={"period": "this_quarter"})
    assert answer["provenance"]["filters"] == {"business": "Development",
                                               "period": "this_quarter"}
    expected, _ = measure_value(publication(), "AR_OPEN", page_filters={"business": "Development"})
    assert Decimal(answer["cards"][0]["value"]) == Decimal(str(expected))


def test_dashboards_assistant_type_is_accepted(client):
    created = client.post(P + "/conversations", json={"assistant_type": "dashboards"})
    assert created.status_code == 201
