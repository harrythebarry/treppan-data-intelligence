"""Rooms: membership, evidence pins, decisions, the shared chart's load and private side panels."""

from decimal import Decimal
from functools import lru_cache

from app.oracle import FinanceOracle
from tests.conftest import SOURCES, as_persona

P = "/api/v1"
MEMBER = as_persona("collections_lead")
OUTSIDER = as_persona("ceo")
CHART = {"kind": "bar", "measures": ["COLLECTIONS_VS_PLAN"], "group_by": ["project"],
         "period": "this_quarter"}
EVIDENCE = {"title": "Treppan Tower, October", "summary": "Collected against plan",
            "value": "94.4", "unit": "%"}


@lru_cache(maxsize=8)
def oracle_at(folder):
    return FinanceOracle(folder)


def oracle(database, as_of):
    return oracle_at(str(database["input_dir"] / f"load_{as_of}"))


def loads_of(client):
    return client.get(P + "/loads").json()["loads"]


def activate(client, load):
    assert client.post(f"{P}/loads/{load['publication_id']}/activate", headers=SOURCES).status_code == 200


def open_room(client, kind="chart", element=CHART, members=("collections_lead",), headers=None):
    response = client.post(P + "/rooms", headers=headers or {}, json={
        "title": "October collections", "kind": kind, "element": element,
        "members": list(members)})
    assert response.status_code == 201, response.text
    return response.json()["id"]


def post(client, room, headers=None, **body):
    return client.post(f"{P}/rooms/{room}/messages", json=body, headers=headers or {})


def test_only_members_can_read_or_post(client):
    room = open_room(client)
    for headers in ({}, MEMBER):
        assert client.get(f"{P}/rooms/{room}", headers=headers).status_code == 200
        assert post(client, room, headers, body="Looking").status_code == 201
        assert [r["id"] for r in client.get(P + "/rooms", headers=headers).json()["rooms"]] == [
            room]
    assert client.get(f"{P}/rooms/{room}", headers=OUTSIDER).status_code == 404
    assert post(client, room, OUTSIDER, body="Let me in").status_code == 404
    assert client.get(f"{P}/rooms/{room}/messages", headers=OUTSIDER).status_code == 404
    assert client.post(f"{P}/rooms/{room}/side-conversation", headers=OUTSIDER).status_code == 404
    assert client.post(f"{P}/rooms/{room}/members", json={"members": ["ceo"]},
                       headers=OUTSIDER).status_code == 404
    assert client.get(P + "/rooms", headers=OUTSIDER).json()["rooms"] == []
    assert client.post(f"{P}/rooms/{room}/members", json={"members": ["ceo"]},
                       headers=MEMBER).status_code == 200
    joined = client.get(f"{P}/rooms/{room}", headers=OUTSIDER).json()
    assert [m["id"] for m in joined["members"]] == ["ceo", "cfo", "collections_lead"]
    assert len(joined["messages"]) == 2


def test_unknown_members_are_refused(client):
    refused = client.post(P + "/rooms", json={"title": "x", "kind": "chart", "element": CHART,
                                              "members": ["nobody"]})
    assert refused.status_code == 422


def test_evidence_gets_sequential_pin_numbers(client):
    room = open_room(client)
    comment = post(client, room, body="A comment carries no pin").json()
    assert comment["kind"] == "comment" and comment["pin_number"] is None
    first = post(client, room, kind="evidence", body="First", evidence=EVIDENCE,
                 anchor={"x": "Treppan Tower"}).json()
    second = post(client, room, MEMBER, body="A comment with a figure", evidence=EVIDENCE).json()
    decided = post(client, room, kind="decision", body="Chase the late invoices",
                   evidence=EVIDENCE).json()
    assert (first["pin_number"], second["pin_number"], decided["pin_number"]) == (1, 2, 3)
    assert second["kind"] == "evidence" and decided["kind"] == "decision"
    empty = post(client, room, kind="evidence", body="No figure")
    assert empty.status_code == 422 and empty.json()["error"]["code"] == "evidence_required"
    messages = client.get(f"{P}/rooms/{room}", headers=MEMBER).json()["messages"]
    assert [m["pin_number"] for m in messages] == [None, 1, 2, 3]
    assert messages[1]["anchor"] == {"x": "Treppan Tower"}
    assert messages[1]["evidence"]["title"] == EVIDENCE["title"]
    assert messages[2]["author_id"] == "collections_lead"
    assert messages[2]["author_name"] == "Collections Lead"
    other = open_room(client)
    assert post(client, other, body="Own numbering", evidence=EVIDENCE).json()["pin_number"] == 1


def test_a_decision_is_refused_until_evidence_exists(client):
    room = open_room(client)
    post(client, room, body="Only talk so far")
    refused = post(client, room, kind="decision", body="Decide now")
    assert refused.status_code == 422 and refused.json()["error"]["code"] == "evidence_required"
    post(client, room, MEMBER, kind="evidence", body="The figure", evidence=EVIDENCE)
    accepted = post(client, room, kind="decision", body="Decide now")
    assert accepted.status_code == 201
    assert accepted.json()["kind"] == "decision" and accepted.json()["pin_number"] is None


def test_the_shared_figure_on_the_opened_load_and_the_latest(client, database):
    loads = loads_of(client)
    activate(client, loads[0])
    room = open_room(client, kind="tile", element={"measure": "AR_OPEN"})
    activate(client, loads[2])
    for query, load, latest in (("", loads[0], False), ("?load=opened", loads[0], False),
                                ("?load=latest", loads[2], True)):
        body = client.get(f"{P}/rooms/{room}{query}").json()
        assert body["load"]["as_of"] == load["as_of"] and body["load"]["is_latest"] is latest
        assert body["load"]["latest_as_of"] == loads[2]["as_of"]
        assert body["error"] is None
        assert Decimal(body["rendered"]["value"]) == oracle(database, load["as_of"]).value(
            "AR_OPEN")
    assert client.get(f"{P}/rooms/{room}?load=newest").status_code == 422


def test_the_shared_chart_respects_the_viewer_access(client, database):
    room = open_room(client, kind="chart", element={
        "kind": "bar", "measures": ["AR_OPEN"], "group_by": ["business"]},
        members=["hospitality_head"])
    latest = oracle(database, loads_of(client)[-1]["as_of"])
    rows = client.get(f"{P}/rooms/{room}", headers=as_persona("hospitality_head")).json()[
        "rendered"]["data"]["rows"]
    scope = {"businesses": ["Hospitality"], "projects": None}
    assert {r["business"]: Decimal(r["ar_open"]) for r in rows} == {
        k[0]: v for k, v in latest.value("AR_OPEN", group_by=["business"], scope=scope).items()}


def test_side_conversations_are_private_per_member(client):
    room = open_room(client)
    mine = client.post(f"{P}/rooms/{room}/side-conversation").json()
    theirs = client.post(f"{P}/rooms/{room}/side-conversation", headers=MEMBER).json()
    assert mine["conversation_id"] != theirs["conversation_id"]
    again = client.post(f"{P}/rooms/{room}/side-conversation").json()
    assert again["conversation_id"] == mine["conversation_id"]
    assert client.get(f"{P}/rooms/{room}").json()["side_conversation_id"] == mine[
        "conversation_id"]
    assert client.get(f"{P}/rooms/{room}", headers=MEMBER).json()["side_conversation_id"] == \
        theirs["conversation_id"]
    assert client.get(f"{P}/conversations/{mine['conversation_id']}",
                      headers=MEMBER).status_code == 404
    assert client.get(f"{P}/conversations/{mine['conversation_id']}").status_code == 200


def test_polling_returns_only_newer_messages(client):
    room = open_room(client)
    ids = [post(client, room, body=f"Message {n}").json()["id"] for n in range(3)]
    newer = client.get(f"{P}/rooms/{room}/messages?after={ids[0]}", headers=MEMBER).json()
    assert [m["id"] for m in newer["messages"]] == ids[1:]
    assert client.get(f"{P}/rooms/{room}/messages?after={ids[-1]}").json()["messages"] == []
    everything = client.get(f"{P}/rooms/{room}/messages").json()["messages"]
    assert [m["id"] for m in everything] == ids
    other = open_room(client)
    post(client, other, body="Elsewhere")
    assert client.get(f"{P}/rooms/{room}/messages?after={ids[-1]}").json()["messages"] == []


def test_room_tasks_are_shown_to_members_only(client):
    room = open_room(client)
    created = client.post(P + "/tasks", json={
        "title": "Chase the late invoices", "measure": "COLLECTIONS_VS_PLAN",
        "filters": {"project": "Treppan Tower", "month": "2026-10-01"}, "target_op": "gte",
        "target_value": 90, "owner_id": "collections_lead", "room_id": room})
    assert created.status_code == 201
    member = client.get(f"{P}/rooms/{room}", headers=MEMBER).json()
    assert [t["id"] for t in member["tasks"]] == [created.json()["id"]]
    assert client.get(f"{P}/rooms/{room}", headers=OUTSIDER).status_code == 404


def test_republished_definitions_on_the_same_load_are_still_that_load(client):
    """A room opened before definitions were republished is not 'behind' a later load."""
    from sqlalchemy import text

    from app.db import engine, publication

    room = open_room(client)
    active = publication()
    with engine("admin").begin() as conn:
        conn.execute(text("""INSERT INTO semantic.models(semantic_version,model)
            SELECT 'older-definitions', model FROM semantic.models WHERE semantic_version=:v"""),
                     {"v": active["semantic_version"]})
        older = conn.execute(text("""INSERT INTO ops.publications(batch_id,semantic_version)
            VALUES(:b,'older-definitions') RETURNING id"""), {"b": active["batch_id"]}).scalar_one()
        conn.execute(text("UPDATE app.rooms SET publication_id=:p WHERE id=:r"),
                     {"p": older, "r": room})
    load = client.get(f"{P}/rooms/{room}").json()["load"]
    assert load["is_latest"] and load["publication_id"] == str(active["id"])
