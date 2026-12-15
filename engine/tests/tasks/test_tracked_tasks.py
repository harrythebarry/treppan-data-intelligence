"""Tasks raised from a figure: Brain holds the task, the engine the link and the facts."""

from datetime import UTC, date, datetime, timedelta
from uuid import uuid4

import pytest

from app.brain.schemas import Fact
from app.db import all_rows, engine, one
from app.lenses import FULL_ACCESS
from app.modules.lens.audience import Directory
from app.modules.tasks import service, verify
from app.platform.outbox import has_figure
from app.semantic_model import MetricRequest, run_request
from tests.conftest import as_persona
from tests.lens.conftest import COLLECTIONS, TOWER

DUE = (date.today() + timedelta(days=30)).isoformat()
TASK = {"title": "Raise collections at Tréppan Tower", "kpi": COLLECTIONS, "slice": TOWER, "where": "", "owner": "layla",
        "target": 90, "due": DUE, "evidence": {"what": "Collections reach the plan", "where": [], "draftedFrom": "figure"}}


def raise_task(desk, who="hana", key=None, expect=201, **more):
    return desk.post(who, "/tracked-tasks", {**TASK, **more}, expect=expect, key=key)


def october(pub):
    rows = run_request(pub, MetricRequest(measures=[COLLECTIONS], group_by=["project"], date_from="2026-10-01",
                                          date_to="2026-10-31"), None, scope=FULL_ACCESS)["rows"]
    return next(float(r[COLLECTIONS.lower()]) for r in rows if r["project"] == TOWER)


def test_the_planted_collections_case_from_the_signal_to_the_verified_task(desk):
    """Signal on load 1, the task in Brain, done on load 2, verified on load 3; a repeated event changes nothing."""
    desk.activate(1)
    s = desk.signal("hana")
    start = desk.get("hana", "/tracked-tasks/suggest", kpi=s["kpi"], slice=s["slice"], signal=s["id"])
    assert start["target"] == 90 and start["direction"] == "min" and start["open"] == []
    assert start["owner"] == "hana" and "layla" in start["owners"]
    assert start["project"] == "prj-trt" and not has_figure(start["title"])

    made = raise_task(desk, signal=s["id"], project=start["project"], workArea="wa-sales")
    assert made["atRaise"] == made["now"] == pytest.approx(october(desk.loads[0]))  # the month the signal is about
    assert made["state"] == "open" and made["project"] == "Tréppan Tower › Sales and collections"
    in_brain = desk.brain.tasks_by_id[made["id"]]
    assert in_brain.link_id == made["link"] and in_brain.raiser_id == "hana" and in_brain.work_area_id == "wa-sales"
    assert desk.get("hana", "/tracked-tasks/suggest", kpi=s["kpi"], slice=s["slice"])["open"][0]["id"] == made["id"]

    desk.activate(2)
    desk.keep_up()
    assert desk.brain.calls_to("add_fact") == []                      # still under way, and the figure has not moved
    desk.brain.mark(made["id"], "done")
    desk.keep_up()
    sent = desk.brain.calls_to("add_fact")
    assert [c["fact"].kind for c in sent] == ["not_met"]
    assert desk.get("hana", f"/tracked-tasks/{made['id']}")["state"] == "awaiting_evidence"
    assert any(n["id"] == f"task-{made['id']}" for n in desk.get("layla", "/home/needs-you"))

    desk.activate(3)
    desk.keep_up()
    last = desk.brain.calls_to("add_fact")[-1]["fact"]
    assert last.kind == "target_met" and last.load_id == str(desk.loads[2]["id"])
    task = desk.get("hana", f"/tracked-tasks/{made['id']}")
    assert task["state"] == "verified" and task["now"] == pytest.approx(october(desk.loads[2])) and task["now"] >= 90
    assert service.verdict(made["id"])["verdict"] == "met"

    # The same event again: Brain ignores it, and the engine has nothing new to say.
    again = desk.brain.add_fact(made["id"], Fact(last.fact_id, last.kind, last.load_id, datetime.now(UTC)))
    assert again.applied is False
    with engine().begin() as conn:
        conn.exec_driver_sql("UPDATE di.tasks_facts SET sent_at=NULL")
    before = len(desk.brain.facts)
    desk.keep_up()
    assert len(desk.brain.facts) == before and desk.brain.tasks_by_id[made["id"]].data_state == "verified"


def test_the_figure_moved_is_said_only_when_two_loads_agree():
    f = verify.fact_for
    assert f(False, ["met"], None) is None and f(False, ["met", "met"], None) == "target_met"
    assert f(False, ["met", "not_met"], None) is None and f(False, ["not_met"], None) is None
    assert f(True, ["met"], None) == "target_met" and f(True, ["not_met"], None) == "not_met"
    assert f(True, ["not_met", "met"], "target_met") is None            # one bad load does not undo a verified task
    assert f(True, ["not_met", "not_met"], "target_met") == "not_met"
    assert f(False, ["under_review"], "target_met") == "under_review" and f(False, ["not_met"], "under_review") == "not_met"


def test_one_request_makes_one_task_however_often_it_is_sent(desk):
    key = uuid4().hex
    first, second = raise_task(desk, key=key), raise_task(desk, key=key)
    assert first["id"] == second["id"] and len(desk.brain.tasks_by_id) == 1
    assert len(all_rows("SELECT 1 FROM di.tasks_links")) == 1


def test_brain_away_raises_nothing_twice(desk):
    key = uuid4().hex
    desk.brain.down = True
    assert raise_task(desk, key=key, expect=503)["code"] == "data_unavailable"
    desk.brain.down = False
    assert raise_task(desk, key=key)["id"] in desk.brain.tasks_by_id and len(desk.brain.tasks_by_id) == 1


def test_a_link_that_was_never_confirmed_is_settled_by_the_sweep(desk, monkeypatch):
    real = desk.brain.create_task

    def made_but_lost(*args, **kwargs):
        from app.brain import BrainUnavailable

        real(*args, **kwargs)
        raise BrainUnavailable("the answer was lost")

    monkeypatch.setattr(desk.brain, "create_task", made_but_lost)
    raise_task(desk, expect=503)
    desk.brain.down = True
    raise_task(desk, expect=503)
    desk.brain.down = False
    assert desk.get("hana", "/tracked-tasks") == []                             # nothing shows before it is confirmed
    with engine().begin() as conn:
        conn.exec_driver_sql("UPDATE di.tasks_links SET status='pending'")
    desk.keep_up()
    assert desk.get("hana", "/tracked-tasks") == []                             # too young to settle
    with engine().begin() as conn:
        conn.exec_driver_sql("UPDATE di.tasks_links SET updated_at=now()-interval '20 minutes'")
    desk.keep_up()
    (only,) = desk.get("hana", "/tracked-tasks")
    assert only["id"] in desk.brain.tasks_by_id and len(all_rows("SELECT 1 FROM di.tasks_links")) == 1


@pytest.mark.parametrize("change,code", [
    ({"title": "Raise collections to 90%"}, "figure_in_title"), ({"target": None}, "needs_target"),
    ({"title": " "}, "invalid"), ({"evidence": {"what": ""}}, "invalid"), ({"due": "2020-01-01"}, "invalid"),
    ({"due": "12 Dec"}, "invalid"), ({"where": "Nowhere"}, "invalid"), ({"kpi": "FREE_CASH"}, "out_of_scope"),
    ({"owner": "nobody"}, "invalid"), ({"slice": "Group"}, None)])
def test_what_a_task_needs(desk, change, code):
    answer = desk.ask("hana", "POST", "/tracked-tasks", {**TASK, **change})
    if code:
        assert answer.json()["code"] == code and desk.brain.tasks_by_id == {}
    else:                                   # "Group" for somebody who sees one company is that company
        assert answer.status_code == 201 and answer.json()["slice"] == "Development"


def test_no_figure_goes_to_brain_with_a_task(desk):
    desk.activate(1)
    raise_task(desk, signal=desk.signal("hana")["id"])
    sent = desk.brain.calls_to("create_task")[0]["request"]
    assert not has_figure(sent.title) and not has_figure(sent.description)
    assert "90" not in str({k: v for k, v in sent.to_json().items() if k not in ("link_id", "due_date")})


def test_a_task_is_seen_by_its_people_and_its_figure_only_by_those_it_is_open_to(desk):
    made = raise_task(desk)                         # raised by Hana, owned by Layla (tracked on receivables, at the tower)
    lead = desk.get("layla", f"/tracked-tasks/{made['id']}")
    assert lead["now"] == made["now"] and lead["target"] == 90 and lead["atRaise"] == made["atRaise"]
    assert desk.get("layla", f"/widgets/w-tracked-{made['id']}/data")["figure"]["value"] is not None
    assert "now" in desk.get("rania", f"/tracked-tasks/{made['id']}")
    desk.ask("yousef", "GET", f"/tracked-tasks/{made['id']}", expect=404)
    assert desk.get("yousef", "/tracked-tasks") == []
    desk.ask("yousef", "POST", f"/tracked-tasks/{made['id']}:watch", expect=404)
    # Once he watches it in Brain it is his to see, with the figure his role opens at Tracked on his own project.
    desk.brain.add_watcher("hana", made["id"], "yousef")
    desk.keep_up()
    assert desk.get("yousef", f"/tracked-tasks/{made['id']}")["now"] == made["now"]
    # A task on a figure his role never opens: the task is his to see, its numbers are not.
    cash = raise_task(desk, "rania", kpi="FREE_CASH", target=123456789, owner="yousef", title="Hold free cash",
                      slice="Group", where="Finance operations")
    assert {"now", "atRaise", "target"} <= set(cash)
    raw = desk.ask("yousef", "GET", f"/tracked-tasks/{cash['id']}", expect=200)
    assert raw.json()["title"] == "Hold free cash" and not {"now", "atRaise", "target"} & set(raw.json())
    assert "123456789" not in raw.text and str(int(cash["now"])) not in raw.text
    assert desk.get("rania", "/tracked-tasks", kpi=COLLECTIONS, slice="Tréppan Tower", open=True)[0]["id"] == made["id"]


def test_watching_goes_through_brain_as_the_person(desk):
    made = raise_task(desk)
    seen = desk.post("rania", f"/tracked-tasks/{made['id']}:watch")
    assert "rania" in seen["watchers"] and desk.brain.calls_to("add_watcher")[0]["acting"] == "rania"
    desk.post("rania", f"/tracked-tasks/{made['id']}:watch")
    assert len(desk.brain.calls_to("add_watcher")) == 1


def test_what_changes_in_brain_is_followed(desk):
    from dataclasses import replace

    made = raise_task(desk)
    desk.brain.tasks_by_id[made["id"]] = replace(desk.brain.tasks_by_id[made["id"]], owner_id="rania", title="Collect")
    desk.keep_up()
    now = desk.get("hana", f"/tracked-tasks/{made['id']}")
    assert now["owner"] == "rania" and now["title"] == "Collect"
    desk.brain.tasks_by_id[made["id"]] = replace(desk.brain.tasks_by_id[made["id"]], deleted=True)
    desk.keep_up()
    desk.ask("hana", "GET", f"/tracked-tasks/{made['id']}", expect=404)
    from app.platform.people import actor_for_person

    assert service.tracked_refs(actor_for_person("hana")) == []


def test_both_apis_read_the_tracked_level_the_same_strict_way(desk):
    """A task shows its figure at Tracked only over rows the person's role covers, whichever API is asked."""
    def old_task(project, owner):
        made = desk.client.post("/api/v1/tasks", json={
            "title": "Collect", "measure": "AR_OPEN", "page_filters": {"project": project}, "target_op": "lte",
            "target_value": 123457, "owner_id": "cfo"}, headers=as_persona("cfo"))
        assert made.status_code == 201, made.text
        with engine().begin() as conn:
            conn.exec_driver_sql("UPDATE app.tasks SET owner_id=%s WHERE id=%s", (owner, made.json()["id"]))
        return made.json()["id"]

    def old(who, task_id):
        from tests.access.conftest import as_brain

        path = f"/api/v1/tasks/{task_id}"
        answer = desk.anonymous.get(path, headers=as_brain(who, "GET", path))
        assert answer.status_code == 200, answer.text
        return answer

    inside, outside = old_task("TRT", "layla"), old_task("LKC", "layla")    # she leads the tower, not Lake Central
    open_, shut = old("layla", inside).json(), old("layla", outside)
    assert open_["figure_level"] == "tracked"
    assert all(open_[k] is not None for k in ("baseline_value", "current_value", "target_value"))
    assert shut.json()["figure_level"] is None
    assert all(shut.json()[k] is None for k in ("baseline_value", "current_value", "target_value"))
    assert float(desk.get("layla", "/figures", kpi="AR_OPEN", slice=TOWER)["value"]) == float(open_["current_value"])
    desk.ask("layla", "GET", "/figures", params={"kpi": "AR_OPEN", "slice": "Lake Central"}, expect=403)

    # The same through a task raised here.
    mine = raise_task(desk, "rania", kpi="AR_OPEN", target=1, direction="max", owner="layla")
    other = raise_task(desk, "rania", kpi="AR_OPEN", target=1, direction="max", owner="layla", slice="Lake Central",
                       where="Finance operations")
    group = raise_task(desk, "rania", kpi="AR_OPEN", target=1, direction="max", owner="layla", slice="Group",
                       where="Finance operations")
    shown = {t["id"]: t for t in desk.get("layla", "/tracked-tasks")}
    assert {"now", "atRaise", "target"} <= set(shown[mine["id"]])
    for closed in (other, group):
        assert not {"now", "atRaise", "target"} & set(shown[closed["id"]])
        assert str(int(closed["now"])) not in desk.ask("layla", "GET", "/tracked-tasks").text


def test_seeing_a_figure_through_ones_own_task_opens_no_other_task_on_it(desk):
    """Yousef watches one task at the tower, which opens its figure to him. The other task on that figure is not his."""
    his = raise_task(desk, watchers=["yousef"], title="His own task")
    other = raise_task(desk, title="A private plan for the tower")
    assert desk.get("yousef", f"/tracked-tasks/{his['id']}")["now"] is not None
    for path, params in (("/tracked-tasks", {}), ("/evidence/figure", {"kpi": COLLECTIONS, "slice": TOWER})):
        answer = desk.ask("yousef", "GET", path, expect=200, params=params).text
        assert his["id"] in answer and other["id"] not in answer and "A private plan" not in answer, path
    desk.ask("yousef", "GET", f"/tracked-tasks/{other['id']}", expect=404)
    desk.ask("yousef", "POST", f"/tracked-tasks/{other['id']}:watch", expect=404)
    assert "yousef" not in desk.get("hana", f"/tracked-tasks/{other['id']}")["watchers"]
    yousef = Directory().actor("yousef")
    listed, hidden = service.around(yousef, COLLECTIONS, TOWER)
    assert [t["id"] for t in listed] == [his["id"]] and hidden == 1
    assert [t["id"].split(":")[0] for t in service.conversations(yousef, COLLECTIONS, TOWER)] == [his["id"]]
    assert {t["id"] for t in desk.get("rania", "/tracked-tasks")} >= {his["id"], other["id"]}


def test_a_watcher_sees_the_figure_through_both_apis_only_where_their_rows_cover_it(desk):
    """Yousef holds receivables at Tracked, at the tower. Watching a task opens its figure there and nowhere else; a
    watcher who can see no figure still sees the task."""
    from tests.access.conftest import as_brain

    def old(project):
        made = desk.client.post("/api/v1/tasks", json={
            "title": "Collect", "measure": "AR_OPEN", "page_filters": {"project": project}, "target_op": "lte",
            "target_value": 123457, "owner_id": "cfo"}, headers=as_persona("cfo")).json()
        with engine().begin() as conn:
            conn.exec_driver_sql("UPDATE app.tasks SET watchers=%s::jsonb WHERE id=%s", ('["yousef"]', made["id"]))
        path = f"/api/v1/tasks/{made['id']}"
        answer = desk.anonymous.get(path, headers=as_brain("yousef", "GET", path))
        assert answer.status_code == 200, answer.text
        return answer

    seen, shut = old("TRT").json(), old("LKC")
    assert seen["figure_level"] == "tracked"
    assert all(seen[k] is not None for k in ("baseline_value", "current_value", "target_value"))
    assert shut.json()["title"] == "Collect" and shut.json()["figure_level"] is None
    assert all(shut.json()[k] is None for k in ("baseline_value", "current_value", "target_value"))

    covered = raise_task(desk, "rania", kpi="AR_OPEN", target=1, direction="max", owner="hana", watchers=["yousef"])
    elsewhere = raise_task(desk, "rania", kpi="AR_OPEN", target=1, direction="max", owner="hana", watchers=["yousef"],
                           slice="Lake Central", where="Finance operations")
    shown = {t["id"]: t for t in desk.get("yousef", "/tracked-tasks")}
    assert shown[covered["id"]]["now"] == covered["now"] and {"atRaise", "target"} <= set(shown[covered["id"]])
    assert shown[elsewhere["id"]]["title"] and not {"now", "atRaise", "target"} & set(shown[elsewhere["id"]])
    assert str(int(elsewhere["now"])) not in desk.ask("yousef", "GET", "/tracked-tasks").text


def test_a_place_the_load_no_longer_has_opens_nothing_to_a_tracked_level(desk):
    from app.platform.actor import acting_as
    from app.platform.people import actor_for_person
    from app.tasks_service import figure_level, place_of

    pub = desk.loads[2]
    task = {"measure_id": "AR_OPEN", "created_by": "cfo", "owner_id": "layla", "watchers": [],
            "request": {"page_filters": {"project": "GONE"}, "filters": {}, "scope": None}}
    assert place_of(pub, task["request"]) is not None
    with acting_as(actor_for_person("layla")):
        assert figure_level(task, pub) is None


def test_the_plan_is_the_target_where_there_is_one(desk):
    assert "target" not in desk.get("rania", "/tracked-tasks/suggest", kpi="AR_OPEN", slice="Group")
    plan = desk.get("rania", "/tracked-tasks/suggest", kpi="COLLECTIONS_ACTUAL", slice=TOWER)
    figure = desk.get("rania", "/figures", kpi="COLLECTIONS_PLAN", slice=TOWER)
    assert plan["target"] == pytest.approx(float(figure["value"])) and plan["direction"] == "min"


def test_a_task_waits_for_a_later_load_and_a_control_puts_it_under_review(desk):
    desk.activate(1)
    made = raise_task(desk, "rania", kpi="AP_OPEN", slice="Group", target=1, direction="max", owner="rania",
                      where="Finance operations")
    assert service.verdict(made["id"]) is None
    desk.activate(2)                                   # the payables control fails on this load
    desk.keep_up()
    assert [c["fact"].kind for c in desk.brain.calls_to("add_fact")] == ["under_review"]
    assert one("SELECT verdict FROM di.tasks_checks")["verdict"] == "under_review"
    assert desk.get("rania", f"/tracked-tasks/{made['id']}")["dataState"] == "under_review"
