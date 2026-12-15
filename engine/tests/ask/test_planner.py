"""What code cannot place goes to the planner, when a model may be asked. The model here is the test double; the worker is
the real one."""

import json

import pytest
from sqlalchemy import text

from app.db import engine
from app.modules.ask import cards, egress, service
from tests.fakes import FakeModels, InventingModel


def lines(answer):
    return [json.loads(line) for line in answer.text.splitlines() if line.strip()]


@pytest.fixture
def quick(monkeypatch):
    """A plain request is not kept waiting in a test."""
    monkeypatch.setattr("app.modules.ask.router.PATIENCE", 0)


def queued(me, question, **kwargs):
    answer = me.ask(question, **kwargs)
    assert answer.status_code == 202 and answer.json()["status"] == "working", answer.text
    return answer.json()["id"]


def test_a_named_figure_is_certified_by_code_even_where_a_model_is_set_up(person, with_model, quick):
    assert person("rania").card("What is our cash balance?")["route"] == "certified"
    assert with_model() == []


def test_a_breakdown_is_composed_labelled_and_holds_code_written_rows(person, with_model, quick):
    me = person("rania")
    id_ = queued(me, "Show me receivables ageing by project and age")
    assert with_model() == ["ask_answer"]
    card = me.ok("GET", f"/ask/answers/{id_}")
    assert card["route"] == "composed" and card["label"] == "Composed from catalogue measures"
    assert card["tables"][0]["rows"] and "AED" in json.dumps(card["tables"])
    assert "widget" not in card and card["signoff"]["state"]
    assert not cards.holds_figure(card["spoken"])


def test_an_exploratory_answer_says_so(person, with_model, quick):
    me = person("rania")
    id_ = queued(me, "Receivables over 60 days by unit for Treppan Tower")
    with_model()
    card = me.ok("GET", f"/ask/answers/{id_}")
    assert card["route"] == "exploratory" and card["label"] == "Exploratory, not certified" and "widget" not in card
    assert "Exploratory" in card["spoken"]


def test_one_kpi_found_by_the_planner_is_the_kpi_itself(person, with_model, quick):
    """The planner says which KPI; the figures service reads it, so the figure and the label are everyone's."""
    me = person("rania")
    id_ = queued(me, "Would you call the receivables position healthy or not")
    with_model()
    card = me.ok("GET", f"/ask/answers/{id_}")
    assert card["route"] == "certified" and card["kpi"] == "AR_OPEN" and card["paragraphs"] and card["widget"] == "w-ar-open"
    assert card["figure"]["value"] == me.ok("GET", "/figures", params={"kpi": "AR_OPEN"})["value"]


def test_why_asks_the_planner_and_falls_back_to_the_movement(person, with_model, quick):
    class Down(FakeModels):
        def structured(self, *args):
            raise egress.NotForThisData()

    me = person("rania")
    id_ = queued(me, "Why did days sales outstanding rise?")
    with_model(Down())
    card = me.ok("GET", f"/ask/answers/{id_}")
    assert card["kpi"] == "DSO" and card["route"] == "certified" and "not why" in card["note"]


def test_a_model_that_goes_away_is_said_plainly_with_questions_that_still_work(person, with_model, quick):
    class Down(FakeModels):
        def structured(self, *args):
            raise egress.NotForThisData()

    me = person("rania")
    id_ = queued(me, "Show me receivables ageing by project and age")
    with_model(Down())
    refused = me.refused("GET", f"/ask/answers/{id_}", "data_unavailable")
    assert refused["detail"] == service.MODEL_DOWN and refused["current"]["options"]


def test_an_invented_figure_is_never_shown(person, with_model, quick):
    me = person("rania")
    id_ = queued(me, "Show me receivables ageing by project and age")
    with_model(InventingModel())
    refused = me.call("GET", f"/ask/answers/{id_}")
    assert refused.status_code == 422 and "12 percent" not in refused.text
    with engine().connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM di.ask_answers WHERE card IS NOT NULL")).scalar() == 0


def test_the_planner_works_with_the_askers_access(person, with_model, quick):
    whole, hers = person("rania"), person("hana")
    ids = [(me, queued(me, "Show me receivables ageing by project and age")) for me in (whole, hers)]
    with_model()
    seen = [json.dumps(me.ok("GET", f"/ask/answers/{id_}")["tables"]) for me, id_ in ids]
    assert seen[0] != seen[1]
    whole.refused("GET", f"/ask/answers/{ids[1][1]}", "not_found")


def test_certified_only_calls_no_model_and_queues_nothing(person, no_model, monkeypatch):
    from app.modules.ask.settings import ask_settings

    monkeypatch.setattr(ask_settings(), "certified_only", True)
    me = person("rania")
    assert me.card("What is our cash balance?")["route"] == "certified"
    me.refused("POST", "/ask", "invalid", json={"question": "Show me receivables ageing by project and age"})
    with engine().connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM ops.jobs WHERE kind='ask_answer'")).scalar() == 0


# -- the stream ---------------------------------------------------------------------------------------------------
STREAM = {"Accept": "application/x-ndjson"}


def streamed(me, question):
    from tests.access.conftest import as_brain

    headers = as_brain(me.who, "POST", "/api/data/v1/ask") | {"Idempotency-Key": f"s-{question}"} | STREAM
    return me.client.post("/api/data/v1/ask", headers=headers, json={"question": question})


def test_a_certified_answer_streams_as_one_card(person, no_model):
    answer = streamed(person("rania"), "What is our cash balance?")
    assert answer.headers["content-type"].startswith("application/x-ndjson") and answer.headers["x-accel-buffering"] == "no"
    said = lines(answer)
    assert [x["type"] for x in said] == ["stage", "answer"] and said[1]["answer"]["kpi"] == "CASH_BALANCE"


def test_a_planned_answer_streams_its_stages_its_words_and_the_card(person, with_model, monkeypatch):
    import threading

    worker = threading.Timer(0.5, with_model)
    worker.start()
    said = lines(streamed(person("rania"), "Show me receivables ageing by project and age"))
    worker.join()
    assert said[-1]["type"] == "answer" and said[-1]["answer"]["route"] == "composed"
    assert "partial" in [x["type"] for x in said] or "stage" in [x["type"] for x in said][1:]


def test_a_question_sent_back_is_a_plain_refusal_and_not_a_stream(person, no_model):
    answer = streamed(person("rania"), "hello")
    assert answer.status_code == 422 and answer.json()["current"]["options"]
