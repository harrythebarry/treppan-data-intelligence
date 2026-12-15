"""A task marked done opens a case; its reviewer decides it; every reader gets it cut to what they may open."""

import json

import pytest

from app.db import all_rows, one
from app.platform.outbox import has_figure
from tests.evidence.conftest import record
from tests.lens.conftest import COLLECTIONS, TOWER, outbox

SECRET = "Bank confirmation for the escrow release"


def test_a_tracked_task_marked_done_opens_a_case_with_what_was_checked_and_its_reviewer_decides_it(ev):
    made = ev.raised()
    ev.tick()
    assert ev.get("hana", "/cases", queue="all") == []                 # nobody has marked it done
    ev.done(made["id"])

    found = ev.case_of("hana", made["id"], queue="review")
    assert found["verdict"] == "contradicted" and found["reviewer"] == "hana" and found["brief"] is True
    shown = ev.get("hana", f"/cases/{found['id']}")
    assert [a["verdict"] for a in shown["assertions"]] == ["contradicted"]
    assert "target at least 90" in shown["assertions"][0]["text"]
    assert shown["artifacts"][0]["side"] == "against" and not has_figure(shown["summary"])
    assert ev.get("hana", f"/tasks/{made['id']}")["state"] == "awaiting_evidence"

    ev.tick()
    assert len(ev.get("hana", "/cases", queue="all")) == 1             # the clock opens one case, however often it runs
    ev.post("layla", f"/cases/{found['id']}:decide", {"what": "accept"}, expect=403)        # the owner does not decide
    ev.post("rania", f"/cases/{found['id']}:decide", {"what": "accept"}, expect=403)        # nor does a role at the group
    assert ev.post("hana", f"/cases/{found['id']}:decide", {"what": "override"}, expect=422)["code"] == "needs_reason"
    decided = ev.post("hana", f"/cases/{found['id']}:decide", {"what": "override", "reason": "The bank confirmed 92% by phone"})
    assert decided["decision"]["by"] == "hana" and decided["decision"]["what"] == "override"
    assert ev.get("layla", f"/tasks/{made['id']}")["state"] == "done_override"

    # A decided case is the record: nothing changes it and nothing opens another.
    for path in (":decide", ":rerun"):
        body = {"what": "accept"} if path == ":decide" else None
        assert ev.post("hana", f"/cases/{found['id']}{path}", body, expect=409)["code"] == "is_record"
    ev.activate(2)
    ev.tick()
    assert len(ev.get("hana", "/cases", queue="all")) == 1
    events = all_rows("SELECT action, before, after, reason FROM di.audit WHERE object_type='case'")
    assert {"case.opened", "case.overridden"} <= {e["action"] for e in events}
    assert "92" not in json.dumps([dict(e) for e in events], default=str)


def test_the_case_follows_the_loads_until_the_figure_is_there_and_every_page_says_verified(ev):
    """Contradicted on the first load, then checked again on each newer one while it is undecided. The task is done, so
    one load that reaches the target is enough: Brain, the task, the tracked list and the case agree."""
    made = ev.raised()
    ev.done(made["id"])
    said = [ev.case_of("hana", made["id"])["verdict"]]
    for load in (2, 3):
        ev.activate(load)
        ev.tick()
        said.append(ev.case_of("hana", made["id"])["verdict"])
    assert said == ["contradicted", "supported", "supported"]
    ev.tick()
    assert {ev.get("hana", f"/tasks/{made['id']}")["state"], ev.get("hana", f"/tracked-tasks/{made['id']}")["state"],
            next(t["state"] for t in ev.get("hana", "/evidence/tracked") if t["id"] == made["id"])} == {"verified"}


@pytest.mark.parametrize(("target", "cases"), [(90, 2), (100_000, 1)])
def test_waiting_for_the_figure_opens_a_new_case_only_when_the_answer_changes(ev, target, cases):
    made = ev.raised(target=target)
    ev.done(made["id"])
    ev.post("hana", f"/cases/{ev.case_of('hana', made['id'])['id']}:decide", {"what": "wait"})
    ev.activate(2)
    ev.tick()
    found = ev.get("hana", "/cases", queue="all")
    assert len(found) == cases and ("decision" not in found[0]) is (cases == 2)


def test_a_described_task_from_any_source_is_checked_in_mail_and_documents(ev):
    task = ev.plain_task()
    ev.describe(task)
    ev.brain.context = [record("mail", "mail-1", "Collections report for November", {"hana", "layla"})]
    ev.done(task)
    found = ev.get("hana", f"/cases/{ev.case_of('hana', task)['id']}")
    said = {a["text"].split(":")[0]: a["verdict"] for a in found["assertions"]}
    assert said == {"Sent mail": "supported", "Project documents": "not_yet"} and found["verdict"] == "not_yet"
    assert [(a["kind"], a["title"], a["matched"]) for a in found["artifacts"]] == [
        ("mail", "Collections report for November", True)]
    query = ev.brain.calls_to("context_search")[-1]["query"]
    assert query.project_ids == ("prj-trt",) and "report" in query.terms

    # The missing document arrives, and the owner asks for another check.
    ev.brain.context.append(record("document", "doc-1", "Collections report, signed"))
    again = ev.post("layla", f"/cases/{found['id']}:rerun")
    assert again["verdict"] == "supported" and len(again["artifacts"]) == 2
    ev.post("hana", f"/cases/{found['id']}:decide", {"what": "accept"})
    assert ev.get("layla", f"/tasks/{task}")["state"] == "verified"


def test_a_record_the_reader_could_not_open_is_counted_and_never_named(ev):
    task = ev.plain_task()
    ev.describe(task)
    ev.brain.context = [record("mail", "mail-secret-7", SECRET, {"layla"}), record("document", "doc-1", "Signed report")]
    ev.done(task)
    case = ev.case_of("hana", task)["id"]
    hers = ev.get("layla", f"/cases/{case}")
    assert SECRET in json.dumps(hers) and hers["hiddenCount"] == 0      # somebody who may open it sees it
    reviewers = ev.ask("hana", "GET", f"/cases/{case}", expect=200).text
    assert json.loads(reviewers)["hiddenCount"] == 1 and json.loads(reviewers)["verdict"] == "supported"
    for words in (SECRET, "mail-secret-7"):
        assert words not in reviewers
        assert words not in ev.ask("hana", "GET", "/cases", params={"queue": "all"}, expect=200).text
        assert words not in ev.ask("hana", "GET", f"/tasks/{task}", expect=200).text
        assert all(words not in json.dumps(e, default=str) for e in outbox())
    stored = one("SELECT * FROM di.evidence_checks WHERE case_id=:c", {"c": case})
    assert SECRET not in json.dumps(dict(stored), default=str)          # only its kind and id are kept


def test_brain_being_away_is_not_the_same_as_nothing_found(ev):
    task = ev.plain_task()
    ev.describe(task)
    ev.brain.context = [record("mail", "mail-1", "Collections report")]
    ev.done(task)
    case = ev.case_of("hana", task)["id"]
    ev.brain.down = True
    shown = ev.get("hana", f"/cases/{case}")
    assert shown["recordsUnread"] is True and shown["hiddenCount"] == 1 and shown["artifacts"] == []
    assert ev.post("hana", f"/cases/{case}:rerun", expect=503)["code"] == "data_unavailable"
    ev.brain.down = False
    assert "recordsUnread" not in ev.get("hana", f"/cases/{case}")


def test_a_place_that_cannot_be_searched_says_who_can_confirm(ev):
    task = ev.plain_task()
    ev.describe(task, where=[{"kind": "bank", "label": "Bank lines"}], confirm="rania")
    ev.done(task)
    found = ev.get("hana", f"/cases/{ev.case_of('hana', task)['id']}")
    assert found["verdict"] == "cannot_check" and "can confirm" in found["assertions"][0]["text"]
    ev.post("hana", f"/cases/{found['id']}:decide", {"what": "confirm"})
    assert [e["recipients"] for e in outbox("case.confirm")] == [["rania"]]


def test_the_figure_of_a_case_is_cut_for_whoever_does_not_see_it(ev):
    """Nadia runs data at the group with no figures open; Rania sees them all."""
    made = ev.raised(who="rania", owner="layla", kpi="FREE_CASH", slice="Group", title="Raise free cash", target=1)
    ev.done(made["id"])
    case = ev.case_of("rania", made["id"])["id"]
    full = ev.get("rania", f"/cases/{case}")
    assert has_figure(full["assertions"][0]["text"].split(",")[2]) and full["artifacts"]
    ev.ask("hana", "GET", f"/cases/{case}", expect=404)
    ev.ask("yousef", "GET", f"/cases/{case}", expect=404)
    assert ev.ask("hana", "GET", "/cases/case-that-is-not-there", expect=404).json()["detail"] == \
        ev.ask("hana", "GET", f"/cases/{case}", expect=404).json()["detail"]


def test_a_reviewer_below_the_figure_gets_the_verdict_without_it(ev):
    """Karim reviews a task on free cash, which his role does not open: the verdict stays, its figures do not."""
    from sqlalchemy import text

    from app.db import engine

    made = ev.raised(who="rania", owner="layla", kpi="FREE_CASH", slice="Group", title="Raise free cash", target=10**13)
    ev.done(made["id"])
    case = ev.case_of("rania", made["id"])["id"]
    with engine().begin() as conn:
        conn.execute(text("UPDATE di.evidence_cases SET reviewer='karim' WHERE id=:c"), {"c": case})
    cut = ev.get("karim", f"/cases/{case}")
    assert cut["verdict"] == "contradicted" and cut["assertions"] == [
        {"verdict": "contradicted", "text": "A check of a figure outside your data access", "closed": True}]
    assert cut["artifacts"] == [] and cut["hiddenCount"] == 1
    page = ev.get("karim", f"/tasks/{made['id']}")
    assert page["kpi"] == {"kpi": "FREE_CASH", "slice": "Group", "direction": "up", "visible": False}
    assert "AED" not in json.dumps(page)


def test_the_owner_asks_and_the_reviewer_accepts_anyway(ev):
    made = ev.raised()
    ev.done(made["id"])
    path = f"/tasks/{made['id']}:override"
    assert ev.post("layla", path, {"reason": ""}, expect=422)["code"] == "needs_reason"
    ev.post("layla", path, {"reason": "The bank holds it until the handover"})
    assert ev.case_of("hana", made["id"])["overrideRequest"]["by"] == "layla"
    assert ev.get("layla", f"/tasks/{made['id']}")["state"] == "awaiting_evidence"      # it waits for the reviewer
    ev.post("layla", path, {"reason": "Again"}, expect=422)


def test_check_now_needs_the_task_marked_done(ev):
    task = ev.plain_task()
    ev.describe(task)
    assert "not marked done" in ev.post("layla", f"/tasks/{task}:check", expect=422)["detail"]
    ev.brain.mark(task, "done")
    assert ev.post("layla", f"/tasks/{task}:check")["case"] == ev.case_of("hana", task)["id"]
    ev.ask("yousef", "POST", f"/tasks/{task}:check", expect=404)


def test_home_says_what_there_is_to_review_without_a_figure(ev):
    made = ev.raised()
    ev.done(made["id"])
    card = ev.get("hana", "/home/summary")["modules"]["evidence"]
    assert card["count"] == 1 and card["label"] == "1 to review" and not has_figure(card["headline"])
    assert any(n["id"].startswith("case-") for n in ev.get("hana", "/home/needs-you"))
    assert not any(n["id"].startswith("case-") for n in ev.get("layla", "/home/needs-you"))
    told = [e for e in outbox() if e["type"].startswith("case.")]
    assert told and all(not has_figure(e["text"]) for e in told)


@pytest.mark.parametrize("who", ["hana", "rania"])
def test_the_tracked_page_says_where_the_case_stands(ev, who):
    made = ev.raised()
    ev.done(made["id"])
    row = next(t for t in ev.get(who, "/evidence/tracked") if t["id"] == made["id"])
    assert row["state"] == "awaiting_evidence" and row["target"] == 90 and row["caseId"].startswith("case-")


def test_a_reviewers_decision_reads_the_same_on_the_task_in_the_room_and_in_the_list(ev):
    room = ev.post("hana", "/rooms", {"title": "Collections at Tréppan Tower", "subject": {"kind": "blank"},
                                      "kpi": COLLECTIONS, "slice": TOWER}, expect=201)["id"]
    made = ev.raised(room=room)

    def states():
        return {ev.get("hana", f"/tasks/{made['id']}")["state"], ev.get("hana", f"/tracked-tasks/{made['id']}")["state"],
                *(t["state"] for t in ev.get("hana", f"/rooms/{room}/tasks") if t["id"] == made["id"]),
                *(t["state"] for t in ev.get("hana", "/tracked-tasks") if t["id"] == made["id"])}

    ev.done(made["id"])
    assert states() == {"awaiting_evidence"}
    found = ev.case_of("hana", made["id"])
    ev.post("hana", f"/cases/{found['id']}:decide", {"what": "override", "reason": "The bank confirmed it by phone"})
    assert states() == {"done_override"}
