"""The audit is read by the data administrator, whose role opens no figure at all. No figure is in it."""

from dataclasses import replace

import pytest

from app.db import one
from tests.leaks.conftest import PLANTED, audit_text
from tests.lens.conftest import TOWER
from tests.lens.test_lenses import CARD
from tests.tasks.test_tracked_tasks import raise_task


@pytest.fixture
def widget(desk):
    return next(w["id"] for w in desk.get("hana", "/widgets") if w["kpi"] == "AR_OPEN" and w["type"] == "kpi")


def alert(widget, **more):
    return {"widget": widget, "slice": TOWER, "op": "above", "value": int(PLANTED), "frequency": "first_load",
            "alsoTell": [], "channels": ["app"], **more}


def test_the_data_administrator_opens_no_figure_and_reads_the_audit(desk):
    for who, sees in (("hana", True), ("nadia", False)):
        answer = desk.ask(who, "GET", "/figures", params={"kpi": "AR_OPEN", "slice": TOWER})
        assert (answer.status_code == 200) is sees
    desk.ask("hana", "GET", "/audit", expect=403)
    assert desk.ask("nadia", "GET", "/audit", expect=200)


def test_an_alert_s_value_is_never_in_the_audit(desk, widget):
    made = desk.post("hana", "/me/alerts", alert(widget), expect=201)
    path = f"/me/alerts/{made['id']}"
    desk.ask("hana", "PATCH", path, {"status": "paused"}, version=1, expect=200)
    assert str(made["value"]).startswith(PLANTED)
    assert made["id"] in audit_text(desk) and PLANTED not in audit_text(desk)
    desk.ask("hana", "DELETE", path, version=2, expect=200)
    assert "alert.deleted" in audit_text(desk) and PLANTED not in audit_text(desk)
    desk.post("hana", f"{path}:restore")
    assert "alert.restored" in audit_text(desk) and PLANTED not in audit_text(desk)


def test_the_figure_an_alert_started_from_is_never_in_the_audit(desk, widget):
    """`changes_by` keeps the figure as its owner read it: a real figure, not a line somebody chose."""
    desk.activate(1)
    made = desk.post("hana", "/me/alerts", alert(widget, op="changes_by", value=5), expect=201)
    digits = str(one("SELECT base_value FROM di.lens_alerts")["base_value"])
    assert float(digits) == float(desk.get("hana", "/figures", kpi="AR_OPEN", slice=TOWER)["value"])
    desk.ask("hana", "DELETE", f"/me/alerts/{made['id']}", version=1, expect=200)
    said = audit_text(desk)
    assert len(digits) > 4 and "alert.deleted" in said and digits not in said


def test_a_lens_s_goal_is_never_in_the_audit(desk):
    desk.activate(1)
    body = {**CARD, "goal": {"op": "min", "value": int(PLANTED)}}
    made = desk.post("hana", "/lenses", body, expect=201)
    assert str(made["goal"]["value"]).startswith(PLANTED)
    assert made["id"] in audit_text(desk) and PLANTED not in audit_text(desk)
    desk.ask("hana", "DELETE", f"/lenses/{made['id']}", version=1, expect=200)
    desk.post("hana", f"/lenses/{made['id']}:restore")
    said = audit_text(desk)
    assert "lens.deleted" in said and "lens.restored" in said and PLANTED not in said


def test_a_rejected_lens_leaves_no_goal_in_the_audit(desk, grants):
    desk.activate(1)
    grants("hod", levels={"receivables": "view"}, parts={"lens": True})
    made = desk.post("karim", "/lenses", {**CARD, "goal": {"op": "min", "value": int(PLANTED)}}, expect=201)
    desk.post("rania", f"/lenses/{made['id']}:reject", version=1)
    said = audit_text(desk)
    assert made["id"] in said and PLANTED not in said


def test_a_task_s_target_is_never_in_the_audit(desk):
    """Brain deletes the task, the engine's link goes to Recently deleted, and the data administrator restores it."""
    desk.activate(1)
    made = raise_task(desk, target=int(PLANTED))
    assert PLANTED in desk.ask("hana", "GET", f"/tracked-tasks/{made['id']}", expect=200).text
    desk.brain.tasks_by_id[made["id"]] = replace(desk.brain.tasks_by_id[made["id"]], deleted=True)
    desk.keep_up()
    gone = [d for d in desk.get("nadia", "/deleted") if d["type"] == "kpi_tag"]
    assert gone and PLANTED not in audit_text(desk)
    desk.post("nadia", f"/deleted/kpi_tag/{gone[0]['id']}:restore")
    said = audit_text(desk)
    assert "kpi_tag.restored" in said and PLANTED not in said


def test_a_reason_with_a_figure_in_it_is_kept_out_of_the_audit(desk):
    desk.activate(1)
    s = desk.signal("hana")
    desk.post("hana", f"/signals/{s['id']}:dismiss", {"reason": f"They still owe AED {PLANTED} this month"})
    assert PLANTED in desk.ask("hana", "GET", f"/signals/{s['id']}", expect=200).text
    said = audit_text(desk)
    assert "signal.dismissed" in said and PLANTED not in said


def test_the_audit_search_does_not_say_whether_a_figure_is_there(desk, widget):
    made = desk.post("hana", "/me/alerts", alert(widget), expect=201)
    desk.ask("hana", "DELETE", f"/me/alerts/{made['id']}", version=1, expect=200)
    assert desk.get("nadia", "/audit", q=made["id"]) != []
    assert desk.get("nadia", "/audit", q=PLANTED) == []


BOARD = {"title": "Where a figure could hide", "widgets": ["w-ar-open"]}
WORDS = f"AED {PLANTED}"


def placed(desk):
    board = desk.post("hana", "/boards", BOARD, expect=201)
    return board, f"/boards/{board['id']}", f"/boards/{board['id']}/pages/{board['pages'][0]['id']}"


def cross_on_a_page(desk):
    board, _, page = placed(desk)
    return desk.ask("hana", "PATCH", page, {"filters": {"cross": WORDS}}, version=board["version"])


def company_on_a_page(desk):
    board, _, page = placed(desk)
    return desk.ask("hana", "PATCH", page, {"filters": {"company": WORDS}}, version=board["version"])


def a_filter_set(desk):
    _, board, _ = placed(desk)
    return desk.ask("hana", "POST", f"{board}/filter-sets", {"name": "Mine", "filters": {"cross": WORDS}})


def a_tile_s_own_filters(desk):
    _, _, page = placed(desk)
    return desk.ask("hana", "POST", f"{page}/widgets", {"widget": "w-ar-open", "ownFilters": {"project": WORDS}})


def a_widget_s_export(desk):
    wide = next(w["id"] for w in desk.get("hana", "/widgets") if w["kpi"] == "AR_OPEN" and w["type"] != "kpi")
    return desk.ask("hana", "POST", f"/widgets/{wide}:export", {"cross": WORDS})


def a_room_s_description(desk):
    return desk.ask("hana", "POST", "/rooms", {"title": "Collections", "description": WORDS, "kpi": "AR_OPEN",
                                               "slice": TOWER, "subject": {"kind": "blank"}})


def a_room_s_title(desk):
    return desk.ask("hana", "POST", "/rooms", {"title": WORDS, "kpi": "AR_OPEN", "slice": TOWER,
                                               "subject": {"kind": "blank"}})


def a_playbook_s_name(desk):
    return desk.ask("rania", "POST", "/playbooks", {"name": WORDS, "what": "The report reached the bank",
                                                    "where": [{"kind": "mail", "label": "Sent mail"}]})


def a_lens_s_owner_and_words(desk):
    return desk.ask("hana", "POST", "/lenses", {**CARD, "objective": WORDS, "owner": WORDS,
                                                "rule": {"kind": "plan", "text": WORDS}})


def how_a_task_is_confirmed(desk):
    here = f"/tasks/{raise_task(desk)['id']}/evidence-description"
    return desk.ask("hana", "PUT", here, version=desk.get("hana", here)["version"], json={
        "what": "The report reached the bank", "where": [{"kind": "mail", "label": "Sent mail"}], "confirm": WORDS,
        "draftedFrom": "manual"})


def a_claim_s_words(desk):
    return desk.ask("hana", "POST", "/claims", {"text": f"Tréppan Tower is owed {WORDS}", "kpi": "AR_OPEN"})


def a_question(desk):
    return desk.ask("hana", "POST", "/ask", {"question": f"Is Tréppan Tower owed {WORDS}?"})


def a_board_s_sentence(desk):
    return desk.ask("hana", "POST", "/boards:from-sentence", {"sentence": f"receivables overdue above {WORDS}"})


MADE = [                # taken by the product: the figure is held where it was typed
    cross_on_a_page, company_on_a_page, a_filter_set, a_tile_s_own_filters, a_room_s_description, a_playbook_s_name,
    a_lens_s_owner_and_words, how_a_task_is_confirmed, a_claim_s_words,
    a_board_s_sentence, a_widget_s_export]
REFUSED = [a_question, a_room_s_title]


@pytest.mark.parametrize("change", [*MADE, *REFUSED], ids=lambda f: f.__name__)
def test_a_figure_somebody_typed_is_never_in_the_audit(desk, change):
    desk.activate(1)
    answer = change(desk)
    if answer.status_code not in ((200, 201, 202) if change in MADE else (404, 422)):
        raise RuntimeError(f"{change.__name__} answered {answer.status_code}: {answer.text[:200]}")
    assert PLANTED not in audit_text(desk), answer.text[:200]
