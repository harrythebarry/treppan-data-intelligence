"""How we will know a task is done, on a task from any source; and the playbooks it can start from."""

import pytest

from app.db import one
from tests.lens.conftest import TOWER

BOOK = {"name": "Hand over keys", "what": "The signed handover form is on file.",
        "where": [{"kind": "documents", "label": "Project documents"}]}


def test_a_task_from_a_meeting_gets_a_draft_that_its_people_save_and_change(ev):
    task = ev.plain_task()
    ev.ask("hana", "GET", f"/tasks/{task}/evidence-description", expect=404)
    draft = ev.get("layla", f"/tasks/{task}/evidence-description:draft", source="meeting")
    assert draft["draftedFrom"] == "meeting" and draft["what"] and draft["confirm"] == "layla"
    assert "meeting" in [w["kind"] for w in draft["where"]]
    ev.ask("hana", "GET", f"/tasks/{task}/evidence-description", expect=404)          # a draft saves nothing

    first = ev.describe(task, who="layla", draftedFrom="meeting", confirm="hana")
    assert first["version"] == 1 and first["confirm"] == "hana" and first["updatedBy"] == "layla"
    assert ev.describe(task, expect=409)["code"] == "version_conflict"                # somebody wrote it first
    second = ev.describe(task, version=1, what="The bank confirms the report")
    assert second["version"] == 2 and second["draftedFrom"] == "meeting"
    page = ev.get("layla", f"/tasks/{task}")
    assert page["descriptionHistory"][0]["what"] == first["what"] and page["fromBrain"] is True
    ev.describe(task, who="yousef", expect=404)
    ev.describe(task, who="rania", version=2, expect=403)                             # sees it, and it is not hers


def test_a_description_names_facts_and_never_a_figure(ev):
    task = ev.plain_task()
    assert ev.describe(task, what="Collections reach 90%", expect=422)["code"] == "invalid"
    assert ev.describe(task, where=[{"kind": "mail", "label": "Mail of 12 Nov"}], expect=422)["code"] == "invalid"
    assert ev.describe(task, where=[], expect=422)["code"] == "invalid"


def test_a_removed_description_comes_back_and_without_one_there_is_nothing_to_check(ev):
    task = ev.plain_task()
    version = ev.describe(task)["version"]
    ev.ask("hana", "DELETE", f"/tasks/{task}/evidence-description", version=version, expect=200)
    ev.done(task)
    assert ev.case_of("hana", task)["verdict"] == "cannot_check"
    assert ev.get("hana", f"/tasks/{task}")["state"] == "not_verified"
    ev.post("hana", f"/tasks/{task}/evidence-description:restore")
    assert ev.post("hana", f"/tasks/{task}:check")["case"] and ev.case_of("hana", task)["verdict"] == "not_yet"


def test_a_tracked_task_keeps_the_description_it_was_raised_with(ev):
    made = ev.raised()
    d = ev.get("layla", f"/tasks/{made['id']}/evidence-description")
    assert d["what"] == "Collections reach the plan" and d["where"] == [{"kind": "figure", "label": "The figure"}]
    page = ev.get("layla", f"/tasks/{made['id']}")
    assert page["kpi"]["slice"] == TOWER and page["gate"]["definition"]["figure"] is True
    assert page["gate"]["status"]["met"] is False


def test_a_playbook_is_made_changed_retired_and_brought_back_and_tasks_keep_their_copy(ev):
    ev.post("hana", "/playbooks", BOOK, expect=403)
    made = ev.post("karim", "/playbooks", BOOK, expect=201)
    task = ev.plain_task()
    ev.describe(task, what=BOOK["what"], where=BOOK["where"], playbook=made["id"], draftedFrom="playbook")
    assert next(p for p in ev.get("hana", "/playbooks") if p["id"] == made["id"])["uses"] == 1
    assert ev.post("karim", "/playbooks", {**BOOK, "name": "hand over KEYS"}, expect=422)["code"] == "invalid"
    changed = ev.ask("karim", "PATCH", f"/playbooks/{made['id']}", {"what": "The buyer has signed."}, version=1, expect=200).json()
    assert changed["version"] == 2
    assert ev.get("hana", f"/tasks/{task}/evidence-description")["what"] == BOOK["what"]
    ev.post("karim", f"/playbooks/{made['id']}:retire", version=2)
    assert made["id"] not in [p["id"] for p in ev.get("hana", "/playbooks")]
    assert made["id"] in [p["id"] for p in ev.get("hana", "/playbooks", retired=True)]
    assert "retiredAt" not in ev.post("karim", f"/playbooks/{made['id']}:restore")
    assert one("SELECT count(*) AS n FROM di.audit WHERE object_type='playbook'")["n"] == 4


@pytest.mark.parametrize("path", ["/tasks/nothing-here", "/tasks/nothing-here/evidence-description"])
def test_a_task_that_is_not_there_is_not_found(ev, path):
    ev.ask("rania", "GET", path, expect=404)
