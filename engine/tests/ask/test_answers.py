"""The certified route: the same figure as a view shows the same person, with its label and source, and no model."""

import json

import pytest
import yaml
from sqlalchemy import text

from app.db import engine
from app.modules.ask import cards, service
from app.platform.errors import DataError

PEOPLE = ["rania", "yusuf", "hana", "karim", "yousef"]


def drawn(person, widget):
    """What the tile shows on a board or a view, read the way the app reads it."""
    answer = person.call("GET", f"/widgets/{widget}/data")
    return answer.json()["figure"] if answer.status_code == 200 else None


@pytest.mark.parametrize("who", PEOPLE)
def test_an_answer_equals_the_same_kpi_on_a_view(person, no_model, who):
    me, closed = person(who), 0
    usual = ["What is our cash balance?", "What are receivables outstanding?", "How much free cash do we have?",
             "What is the budget of our projects?"]
    for question in [*usual, *me.ok("GET", "/ask/suggestions")["items"]]:
        answer = me.ask(question)
        if answer.status_code != 200:
            assert answer.json()["code"] == "out_of_scope", answer.text
            closed += 1
            continue
        card = answer.json()
        if card["kind"] == "definition":
            continue
        figure = drawn(me, card["widget"])
        assert card["figure"]["value"] == figure["value"] and card["slice"] == figure["slice"], question
        assert card["figure"]["change"] == figure.get("change")
        assert card["route"] == "certified" and card["label"] == "Certified KPI" and card["source"]["owner"]
        assert card["asOf"] == figure["asOf"] and card["load"] == figure["load"]
        assert card.get("within") == figure.get("within")
    # A department head and a team member follow tasks and see no figure beyond them.
    assert closed < len(usual) or who in ("karim", "yousef")


def test_the_certified_set_equals_the_signed_off_figures(person, no_model, oracles):
    questions = [q for q in yaml.safe_load(open("context/evaluation.yaml"))["questions"] if q.get("route") == "certified"]
    me, wrong = person("rania"), []
    for q in questions:
        card = me.card(q["question"])
        figure = me.ok("GET", "/figures", params={
            "kpi": card["kpi"], "slice": card["slice"], **({"period": q["request"]["period"]} if q["request"].get("period") else {})})
        if card["figure"]["value"] != figure["value"] or card["kpi"] != q["request"]["measures"][0]:
            wrong.append((q["question"], card["figure"]["value"], figure["value"]))
    assert len(questions) == 20 and not wrong


def test_the_card_draws_a_tile_that_shows_the_same_figure(person, no_model):
    me = person("rania")
    for question in ("What is our cash balance?", "What are receivables outstanding for Treppan Tower?",
                     "What was our revenue last month?", "What is net result for Hospitality in October?"):
        card = me.card(question)
        assert drawn(me, card["widget"])["value"] == card["figure"]["value"], question
    again = [me.card("What was our revenue last month?")["widget"] for _ in range(2)]
    assert again[0] == again[1], "asking again must not make another tile"


def test_the_tile_of_an_answer_goes_on_a_board_and_takes_an_alert(person, no_model):
    me = person("rania")
    card = me.card("What are receivables outstanding for Treppan Tower?")
    board = me.board(widgets=[card["widget"]])
    assert board["pages"][0]["widgets"][0]["widget"] == card["widget"]
    alert = me.ok("POST", "/me/alerts", json={"widget": card["widget"], "slice": "Treppan Tower", "op": "above", "value": 1})
    assert (alert["kpi"], alert["slice"]) == ("AR_OPEN", "Treppan Tower")


def test_a_question_outside_a_persons_access_is_refused_with_questions_they_can_ask(person, no_model):
    hana = person("hana")
    refused = hana.refused("POST", "/ask", "out_of_scope", json={"question": "What is the group's net result this quarter?"})
    options = refused["current"]["options"]
    assert options and all(hana.ask(o).status_code == 200 for o in options)


def test_every_suggestion_gets_an_answer_for_the_person_it_is_offered_to(person, no_model):
    for who in PEOPLE:
        me = person(who)
        for question in me.ok("GET", "/ask/suggestions")["items"]:
            assert me.ask(question).status_code == 200, (who, question)


@pytest.mark.parametrize("question", [
    "Which vendors do we owe the most?", "Forecast our revenue for next year", "hello", "What is the weather?",
    "Why is cash by project so low compared with plan?", "drop table ops.jobs", "cash balance and revenue",
])
def test_what_code_cannot_place_is_sent_back_and_never_guessed(person, no_model, question):
    refused = person("rania").refused("POST", "/ask", "invalid", json={"question": question})
    assert refused["detail"] and 1 <= len(refused["current"]["options"]) <= 3
    assert "figure" not in refused["current"]


def test_why_without_a_model_shows_the_movement_and_says_it_is_not_the_reason(person, no_model):
    card = person("rania").card("Why did days sales outstanding rise?")
    assert card["kind"] == "why" and "not why" in card["note"]


def test_a_definition_needs_no_access_and_shows_no_figure(person, no_model):
    card = person("yousef").card("What does days sales outstanding mean?")
    assert card["kind"] == "definition" and "figure" not in card and card["source"]["definition"]


def test_the_page_lends_the_figure_and_the_place(person, no_model):
    me = person("rania")
    card = me.card("How did it change?", {"widget": "w-ar-open", "filters": {"project": "Treppan Tower"}})
    assert (card["kpi"], card["slice"]) == ("AR_OPEN", "Treppan Tower")
    # A widget nobody has, or a room that is not theirs, lends nothing and tells nothing.
    assert me.ask("How did it change?", {"widget": "w-no-such"}).json()["code"] == "invalid"
    assert me.card("What is our cash balance?", {"room": "no-such-room"})["slice"] == "Group"


def test_the_same_key_answers_once_and_never_another_question(person, no_model):
    me = person("rania")
    first = me.card("What is our cash balance?", key="k-1")
    assert me.card("What is our cash balance?", key="k-1")["id"] == first["id"]
    assert me.ask("What are receivables outstanding?", key="k-1").json()["code"] == "invalid"


def test_an_answer_is_its_askers_alone(person, no_model):
    card = person("rania").card("What is our cash balance?")
    assert person("rania").ok("GET", f"/ask/answers/{card['id']}") == card
    for who in ("yusuf", "hana", "yousef"):
        person(who).refused("GET", f"/ask/answers/{card['id']}", "not_found")


def test_an_answer_closes_when_its_askers_access_shrinks(person, no_model):
    card = person("rania").card("What is our cash balance?")
    moved = [{"role": "analyst", "at": "company", "ref": "Trading"}]
    later = person("rania", pos=moved).call("GET", f"/ask/answers/{card['id']}")
    assert later.json()["code"] == "out_of_scope", later.text


# -- what goes in the audit, and nothing else ----------------------------------------------------------------
def test_the_audit_names_the_figure_and_never_repeats_the_question(person, no_model):
    me = person("rania")
    me.card("What is our cash balance?")
    me.ask("What is the zebra budget of 4411 for Salma?")
    with engine().connect() as conn:
        rows = [dict(r._mapping) for r in conn.execute(text(
            "SELECT actor, action, after FROM di.audit WHERE action LIKE 'ask.%' ORDER BY id"))]
    assert [r["action"] for r in rows] == ["ask.answered", "ask.refused"]
    assert rows[0]["after"]["kpi"] == "CASH_BALANCE" and rows[0]["after"]["route"] == "certified"
    assert not {"zebra", "4411", "salma"} & set(json.dumps(rows[1], default=str).lower().replace('"', " ").split())


# -- spoken and kept by TAI ------------------------------------------------------------------------------------
def test_no_spoken_line_or_reference_holds_a_figure(person, no_model):
    """Every KPI, at the group and at a project: names and directions only."""
    from app.domain import registry_model
    from app.modules.ask.match import names

    me, n = person("rania"), 0
    for id_, words in names(registry_model().measures).items():
        for place in ("", " for Treppan Tower"):
            answer = me.ask(words.ask.rstrip("?") + place + "?")
            if answer.status_code != 200:
                assert place, (id_, answer.text)            # some figures have no project
                continue
            card, n = answer.json(), n + 1
            kept = me.ok("GET", f"/ask/answers/{card['id']}/reference")
            assert card["spoken"] and not cards.holds_figure(card["spoken"]), card["spoken"]
            assert set(kept) == {"type", "id", "title", "route", "spoken"}
            assert not any(cards.holds_figure(str(v)) for v in kept.values()), kept
            assert card["value"] not in json.dumps(kept)
    assert n > 40


def test_the_spoken_line_says_which_way_and_how_it_was_reached():
    up = cards.spoken("Cash balance", "Treppan Tower", "certified", {"change": 3, "compareLabel": "load of 1 Oct"}, signed=True)
    assert up == "Cash balance for Treppan Tower: up on the last load. Certified by finance."
    assert "not yet signed off" in cards.spoken("Revenue", "Group", "certified", {"change": -1, "compareLabel": "x"})
    for risky in ("Overdue over 90 days", "Ninety day receivables", "Half of sales"):
        said = cards.spoken(risky, "Group", "composed")
        assert said == f"{cards.ON_THE_CARD} Composed from catalogue measures." and not cards.holds_figure(said)
    some = cards.spoken("Cash", "Group", "certified", {"change": 1, "compareLabel": "x"}, within=["Development", "Hospitality"])
    assert some.startswith("Cash for Development and Hospitality: up on")
    assert "Block 7" not in cards.spoken("Revenue", "Block 7", "certified")


# -- for other modules ------------------------------------------------------------------------------------------
def test_card_for_room_gives_only_the_askers_own_answer_and_what_it_rests_on(person, no_model, stub_brain):
    from app.platform.people import actor_for_person

    card = person("hana").card("What are receivables outstanding?")
    with engine().connect() as conn:
        row = conn.execute(text("SELECT * FROM di.ask_answers WHERE id=:i"), {"i": card["id"]}).mappings().one()
    posted = service.card_for_room(actor_for_person("hana"), card["id"])
    assert set(posted["card"]) <= {"route", "title", "value", "note", "widget"} and posted["card"]["value"] == card["value"]
    assert posted["kpi"] == "AR_OPEN" and posted["reads"] == row["computed_reads"] and "receivables" in posted["reads"]
    assert "Development" in json.dumps(posted["reads"]), "her Group is Development, and the room must know"
    with pytest.raises(DataError) as refused:
        service.card_for_room(actor_for_person("karim"), card["id"])
    assert refused.value.code == "not_found"


def test_tiles_from_a_sentence_names_what_it_understood_and_what_it_did_not(person, no_model):
    me = person("rania")
    made = me.ok("POST", "/ask/tiles", json={"sentence": "cash balance, receivables outstanding for Treppan Tower and zebras"})
    assert [(t["kpi"], t["slice"]) for t in made["tiles"]] == [("CASH_BALANCE", "Group"), ("AR_OPEN", "Treppan Tower")]
    assert made["missed"] == ["zebras"]
    assert me.ok("POST", "/ask/tiles", json={"sentence": "cash balance"})["tiles"][0]["widget"] == "w-cash-balance"
    me.refused("POST", "/ask/tiles", "invalid", json={"sentence": "zebras"})


def test_a_figure_opened_by_a_task_is_answered_for_that_task_only(person, no_model, stub_brain):
    """Tracked opens one value, now: no history, no tile, and no other place."""
    from app.modules.access import service as access

    access.register_tracked("test_ask", lambda actor: [
        {"id": "t-1", "kpi": "CASH_EXPOSURE", "slice": "Treppan Tower", "owner": "yousef", "raiser": "rania", "watchers": []}]
        if actor.id == "yousef" else [])
    try:
        me = person("yousef")
        (question,) = [s for s in me.ok("GET", "/ask/suggestions")["items"]]
        card = me.card(question)
        assert (card["kpi"], card["slice"]) == ("CASH_EXPOSURE", "Treppan Tower")
        assert card["figure"]["trend"] == [] and card["figure"]["prev"] is None and "widget" not in card
        assert me.ok("GET", f"/ask/answers/{card['id']}")["value"] == card["value"]
        me.refused("POST", "/ask", "out_of_scope", json={"question": "What is our cash exposure?"})
    finally:
        access.register_tracked("test_ask", lambda actor: [])
    me.refused("GET", f"/ask/answers/{card['id']}", "out_of_scope")


def test_a_question_with_no_figure_in_it_offers_what_the_board_shows(person, no_model):
    """"What changed on this board since the last load?" names no figure: the way on is the board's own figures."""
    me = person("rania")
    board = me.board(title="Monday", widgets=[me.card("What was our revenue last month?")["widget"]])
    refused = me.ask(f"What changed on {board['title']} since the last load?", {"board": board["id"]})
    assert refused.status_code == 422, refused.text
    options = refused.json()["current"]["options"]
    assert "revenue" in options[0].lower() and options != me.ask("What changed?").json()["current"]["options"]


def test_cash_at_a_quarter_end_is_that_quarters_last_month_end(person, no_model):
    cfo = person("rania")
    quarter = cfo.ask("What was our cash balance at the end of Q3 2026?").json()
    month = cfo.ask("What was our cash balance at the end of September 2026?").json()
    now = cfo.ask("What is our closing cash?").json()
    assert quarter["route"] == month["route"] == now["route"] == "certified"
    assert quarter["figure"]["value"] == month["figure"]["value"] != now["figure"]["value"]
