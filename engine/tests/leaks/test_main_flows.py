"""The main flows, run through, and what each writes outside the engine's figure answers: the task in Brain, the outbox,
the log, links and titles, and the assistants' audit lines. Where the figures do belong they are looked for first.

A notice holds no digit at all. In a log line, a link or an audit row, an id may hold one and the evidence may not."""

import logging
import re
from datetime import UTC, date, datetime, timedelta
from uuid import uuid4

import pytest

from app.brain.schemas import Fact
from app.db import all_rows, engine, one
from app.modules.boards import places, tiles
from app.modules.tasks import service as tasks_service
from app.platform.outbox import has_figure
from tests.leaks.conftest import PLANTED, audit_text, rows_text, spoken
from tests.lens.conftest import COLLECTIONS, TOWER, outbox
from tests.tasks.test_tracked_tasks import raise_task
from tests.test_lenses import drain

LATER = (date.today() + timedelta(days=30)).isoformat()


@pytest.fixture
def logged():
    """Every line the application logs, at the level it runs at and finer."""
    lines = []

    class Keep(logging.Handler):
        def emit(self, record):
            lines.append(self.format(record))

    keep, held = Keep(), {}
    for name in ("", "syncra", "syncra.api", "uvicorn.access"):
        logger = logging.getLogger(name)
        held[name] = logger.level
        logger.addHandler(keep)
        logger.setLevel(logging.INFO)
    yield lines
    for name, level in held.items():
        logging.getLogger(name).removeHandler(keep)
        logging.getLogger(name).setLevel(level)


@pytest.fixture
def flows(rooms, logged):
    """All of them on three loads. Answers the desk, the figures that were read, and the log."""
    desk = rooms
    tiles.forget_library()
    places.forget_org()
    for who in ("rania", "yusuf", "omar", "hana", "layla"):
        desk.ask(who, "GET", "/access/me", expect=200)
    desk.activate(1)
    seen = {}
    for kpi in ("AR_OPEN", "AR_OVERDUE", COLLECTIONS):
        seen[kpi] = desk.get("hana", "/figures", kpi=kpi, slice=TOWER)["value"]

    # A signal, dismissed with a figure in the reason, and one that becomes a task.
    signals = [s for s in desk.get("hana", "/signals") if s["slice"] != TOWER]
    desk.post("hana", f"/signals/{signals[0]['id']}:dismiss", {"reason": f"They told us AED {PLANTED}"})
    task = raise_task(desk, signal=desk.signal("hana")["id"], project="prj-trt")
    desk.brain.mark(task["id"], "done")

    # An alert, a watch and a board that is sent.
    widget = next(w["id"] for w in desk.get("hana", "/widgets", limit=200) if w["kpi"] == "AR_OPEN" and w["type"] == "kpi")
    desk.post("hana", "/me/alerts", {"widget": widget, "slice": TOWER, "op": "above", "value": 1, "frequency": "every_load",
                                     "alsoTell": ["rania"], "channels": ["app", "email", "whatsapp"]}, expect=201)
    board = desk.post("hana", "/boards", {"title": "What we are owed", "widgets": [widget, "w-ar-overdue"]}, expect=201)
    desk.ask("hana", "PUT", f"/boards/{board['id']}/subscription", {"cadence": "daily", "hour": 8, "channels": ["email"]},
             expect=200)
    with engine().begin() as conn:
        conn.exec_driver_sql("UPDATE di.boards_subscriptions SET next_at=now()-interval '1 minute'")
    desk.clock("boards.sending")
    drain()

    # A room: words with a figure, a decision, its task.
    room = desk.open("hana", members=("rania", "omar"), description=f"We are owed {PLANTED}")
    desk.say("hana", room, f"It is AED {PLANTED}", evidence=[{"kind": "figure", "ref": "AR_OPEN", "slice": TOWER}])
    desk.propose("rania", room, f"Collect {PLANTED} first", tasks=[
        {"title": "Collect from the brokers", "owner": "layla", "due": LATER, "target": 95}])
    desk.post("hana", f"/rooms/{room['id']}/decision:agree")
    with engine().begin() as conn:
        conn.exec_driver_sql("UPDATE di.rooms_messages SET shown_at=now() - interval '1 hour' WHERE NOT held")
        conn.exec_driver_sql("UPDATE di.rooms_members SET read_at=now() - interval '2 hours'")
    desk.clock("rooms.notices")
    desk.close("hana", room)
    desk.clock("rooms.notices")

    # A claim and its case, an answer, and an assistant at the door.
    case = desk.post("hana", "/claims", {"text": f"Receivables open at Treppan Tower is above AED {PLANTED}",
                                         "kpi": "AR_OPEN"}, expect=201)
    drain()
    desk.post("hana", f"/cases/{case['id']}:decide", {"what": "accept", "reason": f"It is {PLANTED} in the books"})
    desk.post("hana", "/ask", {"question": f"What is receivables open at {TOWER}?"})
    for tool, arguments in (("read_figure", {"kpi": "AR_OPEN", "slice": TOWER}),
                            ("read_figure", {"kpi": f"AR {PLANTED}"}), ("ask", {"question": f"Who owes us {PLANTED}?"})):
        desk.ask("hana", "POST", "/mcp", {"jsonrpc": "2.0", "id": uuid4().hex, "method": "tools/call",
                                          "params": {"name": tool, "arguments": arguments}}, expect=200)
    desk.post("hana", "/evidence-packs", {"type": "case", "id": case["id"]}, expect=202)
    drain()

    for load in (2, 3):
        desk.activate(load)
        desk.keep_up()
        desk.clock("evidence.cases")
        desk.clock("rooms.notices")
    return desk, {k: str(v) for k, v in seen.items() if v is not None}, logged


def evidence_digits(seen):
    """The figures as they may be written: whole and without decimals, long enough to mean only themselves."""
    out = {PLANTED}
    for value in seen.values():
        whole = value.split(".")[0].lstrip("-")
        out |= {value} if len(value) > 5 else set()
        out |= {whole} if len(whole) > 4 else set()
    return out


def test_the_flows_hold_the_figures_where_they_belong(flows):
    desk, seen, _ = flows
    digits = evidence_digits(seen)
    assert len(digits) > 2
    assert seen["AR_OPEN"] in desk.ask("hana", "GET", "/figures", params={"kpi": "AR_OPEN", "slice": TOWER}).text
    for table in ("di.rooms_messages", "di.evidence_cases", "di.lens_signals"):
        assert PLANTED in rows_text(f"SELECT * FROM {table}"), table
    kinds = {r["type"] for r in outbox()}
    for kind in ("alert.met", "board.summary", "room.invited", "room.messages", "room.decision", "room.closed"):
        assert kind in kinds, kinds
    assert len(desk.brain.calls_to("create_task")) == 2 and desk.brain.calls_to("add_fact")


def test_no_task_in_brain_says_a_figure(flows):
    desk, seen, _ = flows
    for call in desk.brain.calls_to("create_task"):
        sent = call["request"].to_json()
        assert not has_figure(sent["title"]) and not has_figure(sent["description"] or "")
        assert "target" not in sent
    said = spoken(str([c for c in desk.brain.calls if c[0] in ("create_task", "add_fact", "add_watcher", "notify")]))
    assert not [d for d in evidence_digits(seen) if d in said]
    assert all(set(c["fact"].to_json()) == {"fact_id", "kind", "load_id", "at"} for c in desk.brain.calls_to("add_fact"))


def test_no_notice_holds_a_digit_and_every_link_is_a_path_of_ids(flows):
    desk, seen, _ = flows
    told = outbox()
    assert len(told) > 10
    labels = sorted((k["label"] for k in desk.get("rania", "/kpis", limit=200)), key=len, reverse=True)
    for event in told:
        words = event["text"]
        for label in labels:
            words = words.replace(label, "")
        assert not has_figure(words), event["text"]
        assert event["link"] is None or re.fullmatch(r"/data/[\w/-]+", event["link"]), event["link"]
        assert set(event["object"]) == {"type", "id"}
    assert not [d for d in evidence_digits(seen) if d in spoken(str([(e["text"], e["link"]) for e in told]))]


def test_no_log_line_says_a_figure_a_title_or_a_question(flows):
    _, seen, lines = flows
    requests = [line for line in lines if '"route"' in line or '"path"' in line]
    assert len(requests) > 40, lines[:3]
    raw = spoken("\n".join(lines))
    assert not [d for d in evidence_digits(seen) if d in raw]
    for words in ("What we are owed", "Who owes", "brokers", "They told us", "Collections at Tr"):
        assert words not in raw, words


def test_the_audit_of_every_flow_says_no_figure(flows):
    desk, seen, _ = flows
    said = audit_text(desk)
    for action in ("mcp.read", "mcp.refused", "case.decided", "signal.dismissed", "room.closed", "task.raised", "alert.created"):
        assert action in said, action
    assert not [d for d in evidence_digits(seen) if d in said]


def test_no_object_names_itself_with_a_figure(flows):
    """Titles and addresses the app shows in a tab, a list or a link."""
    desk, seen, _ = flows
    digits = evidence_digits(seen)
    for path, keys in (("/rooms", ("title",)), ("/boards", ("title",)), ("/tracked-tasks", ("title", "url")),
                       ("/evidence/tracked", ("title", "url")), ("/signals", ("headline",)), ("/home/daily", ("text", "to")),
                       ("/home/needs-you", ("title", "detail", "to")), ("/me/alerts", ("title",))):
        for item in desk.get("hana", path):
            said = spoken(" ".join(str(item.get(k) or "") for k in keys))
            assert not [d for d in digits if d in said], (path, said)


def test_no_job_tells_its_stages_with_a_figure(flows):
    """What a job says while it runs, and why it failed, are read by its person and by the operator."""
    _, seen, _ = flows
    assert all_rows("SELECT 1 AS x FROM ops.job_events LIMIT 1")
    raw = rows_text("SELECT stage, detail FROM ops.job_events") + rows_text("SELECT error FROM ops.jobs WHERE error IS NOT NULL")
    assert not [d for d in evidence_digits(seen) if d in raw]


# -- the three loads ------------------------------------------------------------------------------------------
def test_three_loads_with_the_figure_under_review_on_the_second_and_an_event_that_comes_twice(desk):
    """Payables: open on load 1, done on load 2 while its control fails, settled on load 3. Each fact is said once."""
    desk.activate(1)
    made = raise_task(desk, "rania", kpi="AP_OPEN", slice="Group", target=10**12, direction="max", owner="rania",
                      where="Finance operations")
    path = f"/tracked-tasks/{made['id']}"
    kinds = lambda: [c["fact"].kind for c in desk.brain.calls_to("add_fact")]  # noqa: E731
    desk.keep_up()
    assert kinds() == [] and desk.get("rania", path)["state"] == "open"

    desk.activate(2)                                    # the payables control fails on this load
    desk.brain.mark(made["id"], "done")
    for _ in range(3):
        desk.keep_up()
    assert kinds() == ["under_review"] * 2              # as Brain was told it open, and now done
    task = desk.get("rania", path)
    assert task["dataState"] == "under_review" and task["state"] != "verified"
    assert tasks_service.verdict(made["id"])["verdict"] == "under_review"

    desk.activate(3)
    for _ in range(3):
        desk.keep_up()
    assert kinds() == ["under_review"] * 2 + ["target_met"]
    assert desk.get("rania", path)["state"] == "verified"

    # Brain says the same again, and the engine sends its facts again: one fact each, the same state.
    for call in desk.brain.calls_to("add_fact"):
        fact = call["fact"]
        assert desk.brain.add_fact(made["id"], Fact(fact.fact_id, fact.kind, fact.load_id, datetime.now(UTC))).applied is False
    held = dict(desk.brain.facts)
    with engine().begin() as conn:
        conn.exec_driver_sql("UPDATE di.tasks_facts SET sent_at=NULL")
    desk.brain.mark(made["id"], "done")
    desk.keep_up()
    desk.activate(3)
    desk.keep_up()
    assert desk.brain.facts == held and desk.get("rania", path)["state"] == "verified"
    assert one("SELECT count(*) AS n FROM di.tasks_facts")["n"] == 3 == len(held)
    assert {c["fact"].load_id for c in desk.brain.calls_to("add_fact")} == {str(desk.loads[1]["id"]), str(desk.loads[2]["id"])}
