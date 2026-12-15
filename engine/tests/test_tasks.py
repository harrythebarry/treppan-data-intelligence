"""Tasks tracked to a KPI: suggestions, a frozen baseline, the state machine and verification."""

from datetime import date
from decimal import Decimal
from functools import lru_cache

import pytest
from sqlalchemy import text

from app.oracle import FinanceOracle
from tests.conftest import SOURCES, as_persona

P = "/api/v1"
CELL = {"project": "Treppan Tower", "month": "2026-10-01"}
HOSPITALITY = {"businesses": ["Hospitality"], "projects": None}


@lru_cache(maxsize=8)
def oracle_at(folder):
    return FinanceOracle(folder)


def oracle(database, as_of):
    return oracle_at(str(database["input_dir"] / f"load_{as_of}"))


def loads_of(client):
    return client.get(P + "/loads").json()["loads"]


def activate(client, load):
    assert client.post(f"{P}/loads/{load['publication_id']}/activate", headers=SOURCES).status_code == 200


def raise_task(client, headers=None, **changes):
    body = {"title": "Recover the October milestone invoices", "measure": "COLLECTIONS_VS_PLAN",
            "filters": CELL, "target_op": "gte", "target_value": 90,
            "owner_id": "collections_lead", "watchers": ["cfo"]}
    response = client.post(P + "/tasks", json=dict(body, **changes), headers=headers or {})
    assert response.status_code == 201, response.text
    return response.json()["id"]


def task(client, task_id, headers=None):
    response = client.get(f"{P}/tasks/{task_id}", headers=headers or {})
    assert response.status_code == 200, response.text
    return response.json()


def change(client, task_id, headers=None, **body):
    return client.patch(f"{P}/tasks/{task_id}", json=body, headers=headers or {})


def number(value):
    return None if value is None else Decimal(value)


# ---------------------------------------------------------------- suggestions

AREAS = [  # filters, page filters, business, project code
    ({}, {}, None, None),
    ({}, {"business": "Development"}, "Development", None),
    ({}, {"business": "Hospitality"}, "Hospitality", None),
    ({"project": "Treppan Tower"}, {}, "Development", "TRT"),
    ({"project": "Lake Central"}, {}, "Development", "LKC"),
    ({}, {"project": "HTR"}, "Development", "HTR"),
    ({}, {"entity": "FCN"}, "Construction", None),
]
ONE_PER_DEPARTMENT = ["CASH_BALANCE", "NET_RESULT", "AR_OPEN", "AP_OPEN", "SALES_VALUE",
                      "CASH_EXPOSURE", "NET_VAT"]
EXPECTED_OWNER = {
    ("AR_OPEN", 0): None, ("AR_OPEN", 1): "collections_lead",
    ("AR_OPEN", 2): "receivables_supervisor", ("AR_OPEN", 6): "receivables_supervisor",
    ("CASH_EXPOSURE", 1): None, ("CASH_EXPOSURE", 3): "project_finance_trt",
    ("CASH_EXPOSURE", 4): None, ("CASH_EXPOSURE", 5): "project_finance_di",
    ("SALES_VALUE", 1): "head_sales", ("SALES_VALUE", 2): None,
    ("CASH_BALANCE", 0): "treasury_manager", ("NET_RESULT", 2): "hospitality_accountant",
}


def covers(person, business, project):
    """Accountable for the whole area: no business is the group, no project every project."""
    split = lambda v: None if v in (None, "*") else v.split("|")  # noqa: E731
    businesses, projects = split(person["businesses"]), split(person["projects"])
    return ((businesses is None or business in businesses)
            and (projects is None or project in projects))


def test_suggested_owner_comes_from_the_owning_department_and_covers_the_area(client):
    departments = {m["id"]: m["owner"] for m in client.get(P + "/catalog").json()["measures"]}
    for measure in ONE_PER_DEPARTMENT:
        for index, (filters, page, business, project) in enumerate(AREAS):
            response = client.post(P + "/tasks/suggest", json={
                "measure": measure, "filters": filters, "page_filters": page})
            if response.status_code == 422:  # e.g. VAT cannot be filtered by project
                assert response.json()["error"]["code"] == "invalid_request"
                continue
            body = response.json()
            owner = body["owner"]
            assert body["department"] == departments[measure]
            if owner is not None:
                assert owner["department"] == departments[measure], (measure, index, owner)
                assert covers(owner, business, project), (measure, index, owner)
            for watcher in body["watchers"]:
                assert covers(watcher, business, project), (measure, index, watcher)
            if (measure, index) in EXPECTED_OWNER:
                expected = EXPECTED_OWNER[(measure, index)]
                assert (owner or {}).get("person_code") == expected, (measure, index, owner)


def test_suggestion_reads_the_figure_now_and_proposes_a_direction(client, database):
    body = client.post(P + "/tasks/suggest", json={
        "measure": "COLLECTIONS_VS_PLAN", "filters": CELL}).json()
    latest = loads_of(client)[-1]
    assert number(body["value"]) == oracle(database, latest["as_of"]).value(
        "COLLECTIONS_VS_PLAN", filters=CELL)
    assert body["target_op"] == "gte" and body["owner"]["person_code"] == "collections_lead"
    overdue = client.post(P + "/tasks/suggest", json={"measure": "AR_OVERDUE"}).json()
    assert overdue["target_op"] == "lte"


# ---------------------------------------------------------------- baseline and states

def test_baseline_is_frozen_with_the_period_fixed_to_dates(client, database):
    loads = loads_of(client)
    activate(client, loads[0])
    task_id = raise_task(client, filters={"project": "Treppan Tower"}, period="this_month")
    raised = task(client, task_id)
    assert raised["request"]["date_from"] == "2026-10-01"
    assert raised["request"]["date_to"] == "2026-10-31"
    october = dict(filters={"project": "Treppan Tower"}, date_from=date(2026, 10, 1),
                   date_to=date(2026, 10, 31))
    first = oracle(database, loads[0]["as_of"])
    assert number(raised["baseline_value"]) == first.value("COLLECTIONS_VS_PLAN", **october)
    assert raised["baseline_as_of"] == loads[0]["as_of"]
    activate(client, loads[2])
    later = task(client, task_id)
    latest = oracle(database, loads[2]["as_of"])
    assert number(later["current_value"]) == latest.value("COLLECTIONS_VS_PLAN", **october)
    assert later["current_as_of"] == loads[2]["as_of"]
    assert later["request"]["date_from"] == "2026-10-01"
    assert number(later["baseline_value"]) == number(raised["baseline_value"])


def test_done_waits_for_the_figure_and_closes_on_a_later_load(client, database):
    loads = loads_of(client)
    activate(client, loads[0])
    task_id = raise_task(client)
    assert task(client, task_id)["state"] == "open"
    owner = as_persona("collections_lead")
    assert change(client, task_id, owner, work_status="in_progress").status_code == 200
    assert task(client, task_id)["state"] == "in_progress"
    activate(client, loads[1])
    assert change(client, task_id, owner, work_status="done").status_code == 200
    waiting = task(client, task_id)
    assert waiting["state"] == "awaiting_figure" and not waiting["target_met"]
    assert waiting["closed_at"] is None
    assert number(waiting["current_value"]) == oracle(database, loads[1]["as_of"]).value(
        "COLLECTIONS_VS_PLAN", filters=CELL) < 90
    activate(client, loads[2])
    closed = task(client, task_id)
    assert closed["state"] == "closed" and closed["closed_at"] and closed["progress"] == 1.0
    assert number(closed["current_value"]) == oracle(database, loads[2]["as_of"]).value(
        "COLLECTIONS_VS_PLAN", filters=CELL) >= 90
    kinds = [e["kind"] for e in closed["events"]]
    assert kinds[0] == "raised" and kinds[-1] == "closed_verified"
    # History: one entry for each load since the baseline, each equal to the oracle.
    assert [h["as_of"] for h in closed["history"]] == [x["as_of"] for x in loads]
    for entry in closed["history"]:
        assert number(entry["value"]) == oracle(database, entry["as_of"]).value(
            "COLLECTIONS_VS_PLAN", filters=CELL)
    # Closed is final, and switching back to an earlier load does not reopen it.
    assert change(client, task_id, owner, work_status="in_progress").status_code == 409
    for load in loads[:2]:
        activate(client, load)
        again = task(client, task_id)
        assert again["state"] == "closed" and again["current_value"] == closed["current_value"]


def test_history_starts_at_the_baseline_load(client):
    loads = loads_of(client)
    activate(client, loads[1])
    task_id = raise_task(client)
    activate(client, loads[2])
    assert [h["as_of"] for h in task(client, task_id)["history"]] == [
        x["as_of"] for x in loads[1:]]


def test_figure_moved_when_met_but_not_done_then_done_closes(client):
    loads = loads_of(client)
    activate(client, loads[0])
    task_id = raise_task(client)
    activate(client, loads[2])
    moved = task(client, task_id)
    assert moved["state"] == "figure_moved" and moved["target_met"]
    assert moved["work_status"] == "open" and moved["closed_at"] is None
    assert change(client, task_id, as_persona("collections_lead"),
                  work_status="done").status_code == 200
    assert task(client, task_id)["state"] == "closed"


def test_a_task_does_not_close_on_the_load_it_was_raised_on(client):
    """Regression: a target already met when the task was raised closed it on 'done'."""
    task_id = raise_task(client, target_value=50)
    raised = task(client, task_id)
    assert raised["target_met"] and raised["state"] == "open"
    assert change(client, task_id, work_status="done").status_code == 200
    done = task(client, task_id)
    assert done["state"] == "awaiting_figure" and done["closed_at"] is None


def test_cancelling_needs_a_reason_and_is_final(client):
    loads = loads_of(client)
    task_id = raise_task(client)
    refused = change(client, task_id, work_status="cancelled")
    assert refused.status_code == 422 and refused.json()["error"]["code"] == "reason_required"
    blank = change(client, task_id, work_status="cancelled", cancel_reason="   ")
    assert blank.status_code == 422
    assert change(client, task_id, work_status="cancelled",
                  cancel_reason="Handled in the month-end close").status_code == 200
    cancelled = task(client, task_id)
    assert cancelled["state"] == "cancelled"
    assert cancelled["cancel_reason"] == "Handled in the month-end close"
    assert change(client, task_id, work_status="open").status_code == 409
    activate(client, loads[0])
    activate(client, loads[2])
    assert task(client, task_id)["state"] == "cancelled"


# ---------------------------------------------------------------- who may change and see

def test_only_owner_creator_or_full_access_may_change_a_task(client):
    task_id = raise_task(client, headers=as_persona("head_sales"),
                         watchers=["collections_lead", "hospitality_head"],
                         owner_id="project_finance_trt")
    for outsider in ("collections_lead", "hospitality_head"):  # watchers only
        refused = change(client, task_id, as_persona(outsider), work_status="in_progress")
        assert refused.status_code == 403, outsider
    for allowed in ("project_finance_trt", "head_sales", "ceo"):
        assert change(client, task_id, as_persona(allowed), note=allowed).status_code == 200


def test_restricted_people_see_only_their_own_tasks(client):
    task_id = raise_task(client, watchers=["head_sales"])
    assert task_id in [t["id"] for t in client.get(P + "/tasks").json()["tasks"]]
    for involved in ("collections_lead", "head_sales"):
        listed = client.get(P + "/tasks", headers=as_persona(involved)).json()["tasks"]
        assert [t["id"] for t in listed] == [task_id]
    outsider = as_persona("hospitality_head")
    assert client.get(P + "/tasks", headers=outsider).json()["tasks"] == []
    assert client.get(f"{P}/tasks/{task_id}", headers=outsider).status_code == 404
    assert client.get(P + "/tasks", headers=as_persona("ceo")).json()["tasks"][0]["id"] == task_id


def test_full_access_means_every_business_and_every_project(client):
    """Regression: access to every business with a project list counted as full access."""
    from app.db import engine
    from app.identity import clear_cache

    with engine().begin() as conn:
        conn.execute(text("""INSERT INTO app.personas(id,name,title,department,businesses,projects)
            VALUES('group_trt','Group TRT reviewer','Reviewer','Finance',NULL,'["TRT"]')"""))
    clear_cache()
    try:
        task_id = raise_task(client)
        reviewer = as_persona("group_trt")
        assert change(client, task_id, reviewer, note="x").status_code == 403
        assert client.get(P + "/tasks", headers=reviewer).json()["tasks"] == []
    finally:
        with engine().begin() as conn:
            conn.execute(text("DELETE FROM app.personas WHERE id='group_trt'"))
        clear_cache()


def test_verification_reads_with_full_access_whoever_looks(client, database):
    loads = loads_of(client)
    filters = {"project": "Lake Central"}
    task_id = raise_task(client, measure="AR_OVERDUE", filters=filters, target_op="lte",
                         target_value=100000, watchers=["hospitality_head"])
    expected = oracle(database, loads[2]["as_of"]).value("AR_OVERDUE", filters=filters)
    assert expected is not None and oracle(database, loads[2]["as_of"]).value(
        "AR_OVERDUE", filters=filters, scope=HOSPITALITY) is None
    # A watcher keeps the task, but a task never opens a figure outside the rows their role covers
    # (docs/ARCHITECTURE.md section 4): no value, and the number nowhere in the answer.
    raw = client.get(f"{P}/tasks/{task_id}", headers=as_persona("hospitality_head"))
    seen = raw.json()
    assert raw.status_code == 200 and seen["id"] == task_id and seen["figure_level"] is None
    assert all(seen[k] is None for k in ("baseline_value", "current_value", "target_value"))
    assert seen["history"] == []
    assert len(str(int(expected))) > 4 and str(int(expected)) not in raw.text.replace(",", "")
    owner = task(client, task_id)
    assert number(owner["current_value"]) == expected == number(owner["baseline_value"])
    mine = task(client, task_id)["history"]
    assert mine and all(number(h["value"]) == oracle(database, h["as_of"]).value(
        "AR_OVERDUE", filters=filters) for h in mine)


def test_a_restricted_creator_freezes_their_own_scope(client, database):
    """Regression: a task raised by a restricted person read the group figure."""
    loads = loads_of(client)
    task_id = raise_task(client, headers=as_persona("hospitality_head"), measure="AR_OPEN",
                         filters={}, target_op="lte", target_value=1, owner_id="hospitality_head",
                         watchers=[])
    latest = oracle(database, loads[2]["as_of"])
    mine = latest.value("AR_OPEN", scope=HOSPITALITY)
    assert mine != latest.value("AR_OPEN")
    for viewer in ("hospitality_head", "cfo"):
        seen = task(client, task_id, as_persona(viewer))
        assert number(seen["baseline_value"]) == mine == number(seen["current_value"])
    suggestion = client.post(P + "/tasks/suggest", json={"measure": "AR_OPEN"},
                             headers=as_persona("hospitality_head")).json()
    assert number(suggestion["value"]) == mine


def test_a_task_joins_a_room_only_through_a_member(client):
    room = client.post(P + "/rooms", json={"title": "Overdue", "kind": "tile",
                                           "element": {"measure": "AR_OVERDUE"}}).json()["id"]
    refused = client.post(P + "/tasks", headers=as_persona("ceo"), json={
        "title": "x", "measure": "AR_OVERDUE", "target_op": "lte", "target_value": 1,
        "owner_id": "cfo", "room_id": room})
    assert refused.status_code == 404
    raise_task(client, room_id=room)
    assert len(client.get(f"{P}/rooms/{room}").json()["tasks"]) == 1


# ---------------------------------------------------------------- progress and values

def test_figures_travel_as_strings(client):
    raw = task(client, raise_task(client))
    for key in ("baseline_value", "target_value", "current_value"):
        assert isinstance(raw[key], str), key
    assert Decimal(raw["target_value"]) == 90


def test_progress_for_a_falling_target(client, database):
    loads = loads_of(client)
    activate(client, loads[0])
    task_id = raise_task(client, measure="AR_OVERDUE", filters={}, target_op="lte",
                         target_value=13000000)
    start = oracle(database, loads[0]["as_of"]).value("AR_OVERDUE")
    for load in loads[1:]:
        activate(client, load)
        now = oracle(database, load["as_of"]).value("AR_OVERDUE")
        seen = task(client, task_id)
        expected = max(0, min(1, (now - start) / (Decimal(13000000) - start)))
        assert not seen["target_met"] and seen["progress"] == pytest.approx(float(expected))
        assert 0 < seen["progress"] < 1


def test_progress_when_the_target_equals_the_baseline(client, database):
    """Regression: progress was missing when the target equalled the baseline."""
    loads = loads_of(client)
    activate(client, loads[0])
    start = oracle(database, loads[0]["as_of"]).value("AR_OVERDUE")
    task_id = raise_task(client, measure="AR_OVERDUE", filters={}, target_op="gte",
                         target_value=float(start))
    assert task(client, task_id)["progress"] == 1.0
    activate(client, loads[1])
    later = task(client, task_id)
    assert not later["target_met"] and later["progress"] == 0.0 and later["state"] == "open"
