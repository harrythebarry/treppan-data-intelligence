"""The assistants' door: the figure the app shows this person, nothing the app would refuse, and one audit row a call."""

import json

import pytest
from sqlalchemy import text

from app.db import engine
from app.modules.ask import cards, egress
from app.modules.ask.settings import ask_settings

READS = {"list_kpis", "read_figure", "query_kpi", "read_evidence", "ask", "read_answer"}


def audited():
    with engine().connect() as conn:
        return [dict(r._mapping) for r in conn.execute(text(
            "SELECT actor, actor_kind, action, object_id, after FROM di.audit WHERE action LIKE 'mcp.%' ORDER BY id"))]


def test_an_assistant_connects_and_finds_read_only_tools(person):
    me = person("rania")
    hello = me.rpc("initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "a", "version": "1"}})
    assert hello["result"]["protocolVersion"] == "2025-06-18" and "tools" in hello["result"]["capabilities"]
    note = me.call("POST", "/mcp", json={"jsonrpc": "2.0", "method": "notifications/initialized"})
    assert note.status_code == 202 and not note.content
    tools = me.rpc("tools/list")["result"]["tools"]
    assert {t["name"] for t in tools} == READS
    assert all(t["annotations"]["readOnlyHint"] and t["inputSchema"]["additionalProperties"] is False for t in tools)


@pytest.mark.parametrize("who", ["rania", "yusuf", "hana"])
def test_the_same_figure_through_the_door_the_app_and_ask(person, no_model, who):
    me = person(who)
    for kpi, question in (("AR_OPEN", "What are receivables outstanding?"), ("AR_OVERDUE", "How much of our receivables is overdue?")):
        shown = me.ok("GET", "/figures", params={"kpi": kpi})
        read, refused = me.tool("read_figure", kpi=kpi)
        asked, _ = me.tool("ask", question=question)
        row, _ = me.tool("query_kpi", kpis=[kpi])
        assert not refused
        assert shown["value"] == read["figure"]["value"] == asked["figure"]["value"] == row["rows"][0][kpi.lower()]
        assert read["label"] == asked["label"] == row["label"] == "Certified KPI"
        assert read["source"]["owner"] and read["value"] == me.card(question)["value"]
        assert read.get("within") == shown.get("within") == row.get("within")


def test_what_the_app_refuses_the_door_refuses(person, no_model):
    for who in ("karim", "yousef"):
        me = person(who)
        for tool, arguments in (("read_figure", {"kpi": "CASH_BALANCE"}), ("query_kpi", {"kpis": ["CASH_BALANCE"], "by": ["business"]}),
                                ("ask", {"question": "What is our cash balance?"})):
            said, refused = me.tool(tool, **arguments)
            assert refused and said["code"] == "out_of_scope", (who, tool, said)
        shown, _ = me.tool("read_evidence", kpi="CASH_BALANCE")
        assert "figure" not in shown and not shown.get("transactions") and shown["hiddenCount"]
    said, refused = person("hana").tool("read_figure", kpi="AR_OPEN", slice="Hospitality")
    assert refused and said["code"] == "out_of_scope"
    said, refused = person("hana").tool("query_kpi", kpis=["AR_OPEN"], slice="Hospitality")
    assert refused and said["code"] == "out_of_scope"


def test_a_breakdown_is_cut_to_the_person_and_labelled_composed(person, no_model):
    said, refused = person("hana").tool("query_kpi", kpis=["AR_OPEN"], by=["business"])
    assert not refused and [r["business"] for r in said["rows"]] == ["Development"]
    assert said["label"] == cards.LABELS["composed"] and said["within"] == ["Development"]


@pytest.mark.parametrize("tool,arguments", [
    ("read_figure", {"kpi": "CASH_PLANS"}), ("read_figure", {"kpi": "AR_OPEN", "period": "2025-01"}),
    ("read_figure", {"kpi": "AR_OPEN", "sql": "select 1"}), ("query_kpi", {"kpis": ["AR_OPEN"], "by": ["zebra"]}),
    ("query_kpi", {"kpis": ["AR_OPEN"], "where": {"business": ["Hospitality"]}}), ("query_kpi", {"kpis": []}),
    ("read_answer", {"id": "x" * 26}), ("ask", {"question": "What is the weather?"}),
])
def test_what_cannot_be_read_is_refused_and_never_guessed(person, no_model, tool, arguments):
    said, refused = person("rania").tool(tool, **arguments)
    assert refused and said["code"] in ("invalid", "not_found") and "zebra" not in json.dumps(said)


def test_every_call_is_audited_as_the_person_and_repeats_nothing_they_typed(person, no_model):
    me = person("hana")
    me.tool("read_figure", kpi="AR_OPEN")
    me.tool("read_figure", kpi="CASH_BALANCE")
    me.tool("read_figure", kpi="SECRET-4411")
    me.tool("ask", question="What is the password 4411 of Salma?")
    me.rpc("tools/call", {"name": "drop_4411"})
    rows = audited()
    assert [(r["action"], r["object_id"]) for r in rows] == [
        ("mcp.read", "read_figure"), ("mcp.refused", "read_figure"), ("mcp.refused", "read_figure"), ("mcp.refused", "ask"),
        ("mcp.refused", "unknown")]
    assert {(r["actor"], r["actor_kind"]) for r in rows} == {("hana", "person")}
    assert rows[0]["after"] == {"kpi": "AR_OPEN", "slice": "Group"}
    assert "4411" not in json.dumps(rows) and "Salma" not in json.dumps(rows)


def test_the_door_needs_a_persons_own_token_and_changes_nothing(anonymous, person, no_model):
    ask = {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}
    assert anonymous.post("/api/data/v1/mcp", json=ask).status_code == 401
    me = person("rania")
    with engine().connect() as conn:
        count = text("SELECT (SELECT count(*) FROM di.boards_widgets) + (SELECT count(*) FROM di.ask_tiles)")
        before = conn.execute(count).scalar()
        me.tool("ask", question="What are receivables outstanding for Treppan Tower?")
        assert conn.execute(count).scalar() == before


def test_real_data_reaches_an_assistant_only_when_the_operator_allows_it(person, no_model, monkeypatch):
    monkeypatch.setattr(egress, "only_sample_data", lambda: False)
    me = person("rania")
    for tool, arguments in (("read_figure", {"kpi": "AR_OPEN"}), ("ask", {"question": "What is our cash balance?"}),
                            ("query_kpi", {"kpis": ["AR_OPEN"]}), ("read_evidence", {"kpi": "AR_OPEN"})):
        said, refused = me.tool(tool, **arguments)
        assert refused and said["code"] == "data_unavailable"
    assert not me.tool("list_kpis")[1]
    assert me.card("What is our cash balance?")["value"], "the app itself still answers"
    monkeypatch.setattr(ask_settings(), "assistant_is_local", True)
    assert not me.tool("read_figure", kpi="AR_OPEN")[1]


def test_an_answer_is_read_again_by_its_reference(person, no_model):
    me = person("rania")
    asked, _ = me.tool("ask", question="What is our cash balance?")
    again, _ = me.tool("read_answer", id=asked["reference"]["id"])
    assert again == asked
    assert not any(cards.holds_figure(str(v)) for v in asked["reference"].values())
    assert person("yusuf").tool("read_answer", id=asked["reference"]["id"])[0]["code"] == "not_found"


@pytest.mark.parametrize("message,code", [
    ([{"jsonrpc": "2.0", "id": 1, "method": "ping"}], -32600), ({"id": 1, "method": "ping"}, -32600),
    ({"jsonrpc": "2.0", "id": True, "method": "ping"}, -32600), ({"jsonrpc": "2.0", "id": 1, "method": "resources/list"}, -32601),
    ({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": [1]}, -32602),
])
def test_a_malformed_message_is_a_protocol_error(person, message, code):
    assert person("rania").call("POST", "/mcp", json=message).json()["error"]["code"] == code


def test_the_period_of_an_answer_can_be_handed_back_as_it_was_written(person, no_model):
    """An assistant reads "October 2026" on a card and asks for another figure of the same period."""
    me = person("rania")
    for period, label in [("last_month", "Last month"), ("2026-10", "October 2026"), ("2026-Q3", "Q3 2026"), ("2025", "2025"),
                          ("year_to_date", "Year to date"), ("2026-11", "November 2026 to date")]:
        by_id, _ = me.tool("read_figure", kpi="REVENUE", period=period)
        by_label, refused = me.tool("read_figure", kpi="REVENUE", period=by_id["period"])
        assert not refused and by_label["figure"] == by_id["figure"], (by_id["period"], by_label)
        assert me.tool("read_figure", kpi="REVENUE", period=label)[0]["figure"] == by_id["figure"], label
    said, refused = me.tool("read_figure", kpi="REVENUE", period="since the move")
    assert refused and said["detail"].startswith("That is not a period.")
