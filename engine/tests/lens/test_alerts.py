"""Personal alerts, watches and the day's five."""

from datetime import date
from uuid import uuid4

import pytest

from app.brain.schemas import ContextItem
from app.db import all_rows, engine, one
from app.modules.lens import attention, follow
from app.platform.outbox import has_figure
from tests.lens.conftest import TOWER, outbox
from tests.test_lenses import drain

AR = "w-ar-open"


@pytest.fixture
def widget(desk):
    return next(w["id"] for w in desk.get("hana", "/widgets") if w["kpi"] == "AR_OPEN" and w["type"] == "kpi")


def alert(widget, **more):
    return {"widget": widget, "slice": TOWER, "op": "above", "value": 1, "frequency": "first_load", "alsoTell": [],
            "channels": ["app", "email"], **more}


def test_an_alert_is_told_once_for_each_crossing_when_two_loads_agree(desk, widget):
    desk.activate(1)
    made = desk.post("hana", "/me/alerts", alert(widget, alsoTell=["rania"]), expect=201)
    assert made["owner"] == "hana" and made["status"] == "on" and made["kpi"] == "AR_OPEN"
    desk.activate(2)
    assert outbox("alert.met") == []
    desk.activate(3)
    told = outbox("alert.met")
    assert {r["recipients"][0] for r in told} == {"hana", "rania"}
    assert told[0]["text"] == "Treppan Tower Receivables open is above its alert line" or not has_figure(told[0]["text"])
    assert one("SELECT told_crossing FROM di.lens_alerts")["told_crossing"] is True


def test_nobody_is_told_of_a_figure_their_access_does_not_cover(desk, widget):
    for who in ("rania", "hana", "layla", "karim"):
        desk.get(who, "/me/alerts")                    # the app has met them
    refused = desk.ask("hana", "POST", "/me/alerts", alert(widget, alsoTell=["layla"]))
    assert refused.json()["code"] == "out_of_scope"
    able = desk.get("hana", "/me/alerts/recipients", widget=widget, slice=TOWER)
    assert "rania" in able and not {"layla", "karim", "hana"} & set(able)
    desk.ask("layla", "POST", "/me/alerts", alert(widget), expect=403)


def test_access_lost_after_the_alert_was_made_stops_it(desk, widget, access_hooks):
    from app.platform.people import actor_for_person

    desk.post("hana", "/me/alerts", alert(widget, frequency="every_load"), expect=201)
    desk.activate(1)
    with engine().begin() as conn:
        access_hooks.update_grants(conn, actor_for_person("rania"), "recv", {"levels": {"receivables": "none"}}, "A test")
    desk.activate(2)
    desk.activate(3)
    assert outbox("alert.met") == []
    assert desk.get("hana", "/me/alerts")[0]["slice"] == TOWER      # still theirs to change or delete


def test_an_alert_belongs_to_its_owner(desk, widget):
    made = desk.post("hana", "/me/alerts", alert(widget), expect=201)
    path = f"/me/alerts/{made['id']}"
    assert desk.ask("rania", "PATCH", path, {"status": "paused"}, version=1).json()["code"] == "not_owner"
    assert desk.ask("rania", "DELETE", path, version=1).json()["code"] == "not_owner"
    assert desk.ask("hana", "PATCH", path, {"status": "paused"}, version=1, expect=200).json()["status"] == "paused"
    assert desk.ask("hana", "PATCH", path, {"value": 5}, version=1).json()["code"] == "version_conflict"
    assert desk.ask("hana", "PATCH", path, {"channels": []}, version=2).json()["code"] == "invalid"
    desk.ask("hana", "DELETE", path, version=2, expect=200)
    assert desk.get("hana", "/me/alerts") == []
    assert desk.post("hana", f"{path}:restore")["id"] == made["id"]
    for who in ("rania", "yousef"):
        assert desk.get(who, "/me/alerts") == []


def test_tell_me_when_from_a_meeting_is_one_alert_however_often_it_is_sent(desk, widget):
    body = alert(widget, source={"meeting": "mtg-1", "statement": "st-1"})
    first = desk.post("hana", "/me/alerts", body, expect=201)
    again = desk.post("hana", "/me/alerts", body, expect=201, key=uuid4().hex)
    assert first["id"] == again["id"] and first["source"]["statement"] == "st-1" and len(desk.get("hana", "/me/alerts")) == 1


def test_changes_by_starts_again_from_where_the_figure_is(desk, widget):
    desk.activate(1)
    desk.post("hana", "/me/alerts", alert(widget, op="changes_by", value=0.01, frequency="every_load"), expect=201)
    with engine().begin() as conn:
        conn.exec_driver_sql("UPDATE di.lens_alerts SET base_value=1")
    desk.activate(2)
    desk.activate(3)
    assert len(outbox("alert.met")) == 1
    row = one("SELECT * FROM di.lens_alerts")
    assert row["base_value"] > 1 and row["met_loads"] == 0 and row["told_crossing"] is False


def test_nobody_hears_of_more_than_five_things_a_day(desk, widget):
    for _ in range(7):
        desk.post("hana", "/me/alerts", alert(widget, frequency="every_load"), expect=201)
    one_day = date(2026, 12, 9)
    for n in (1, 2, 3):
        desk.activate(n, day=one_day)
    by_person = {}
    for r in outbox():
        by_person[r["recipients"][0]] = by_person.get(r["recipients"][0], 0) + 1
    assert by_person["hana"] == 5 and max(by_person.values()) <= 5
    assert len(desk.get("hana", "/home/daily")) <= 5
    with engine().begin() as conn:
        extra = attention.Item("evt_other", "room.answer", "room", "r-one", "A digest", "/data/rooms/r-one", 0)
        assert attention.tell(conn, "hana", [extra], one_day) == []           # any module's news is in the same five
        assert attention.tell(conn, "hana", [extra], date(2026, 12, 10)) == [extra]
        assert attention.tell(conn, "hana", [extra], date(2026, 12, 11)) == []    # the same news is told once


def test_what_a_later_load_of_the_day_finds_is_told_the_next_day(desk):
    day = date(2026, 12, 9)
    desk.activate(1, day=day)
    desk.activate(2, day=day)
    assert outbox("signal.%") == []
    assert desk.signal("hana")["state"] == "escalated"                        # in the app at once
    desk.activate(3, day=date(2026, 12, 10))
    assert desk.signal("hana")["id"] in {r["object"]["id"] for r in outbox("signal.escalated")}


def test_home_shows_what_was_told_and_only_while_it_may_be_read(desk, access_hooks, days):
    from app.platform.people import actor_for_person

    desk.activate(1)
    desk.activate(2)
    told = [i for i in desk.get("hana", "/home/daily") if i["id"].startswith("evt_signal")]
    assert told and not any(has_figure(i["text"]) for i in told)
    assert desk.get("hana", "/home/summary")["modules"]["lens"]["count"] > 0
    assert any(n["module"] == "lens" for n in desk.get("hana", "/home/needs-you"))
    with engine().begin() as conn:
        access_hooks.update_grants(conn, actor_for_person("rania"), "recv", {"levels": {"receivables": "none"}}, "A test")
    assert not [i for i in desk.get("hana", "/home/daily") if i["id"].startswith("evt_signal")]


# -- watches ------------------------------------------------------------------------------------------
def mail(n, title, readers=None, project="prj-trt"):
    return ContextItem("mail", f"m{n}", title, f"/mail/{n}", project_id=project), readers


def test_a_watch_tells_its_owner_of_what_is_new_and_what_brain_lets_them_open(desk, widget):
    desk.brain.context = [mail(1, "Before the watch")]
    desk.post("hana", "/me/watches", {"widget": widget, "sources": ["mail"], "about": TOWER, "frequency": "live"}, expect=201)
    assert follow.live_watches()
    drain()
    assert outbox("watch.found") == []                                         # what was there already is not news
    desk.brain.context += [mail(2, "Handover letter for block 4"), mail(3, "Not for her", {"rania"})]
    follow.live_watches()
    drain()
    told = outbox("watch.found")
    assert [r["recipients"] for r in told] == [["hana"]] and told[0]["text"] == "Mail: Handover letter for block four"
    follow.live_watches()
    drain()
    assert len(outbox("watch.found")) == 1
    asked = desk.brain.calls_to("context_search")[-1]
    assert asked["acting"] == "hana" and asked["query"].project_ids == ("prj-trt",)


def test_a_watch_survives_brain_being_away_and_a_digest_waits_for_the_days_first_load(desk, widget):
    made = desk.post("hana", "/me/watches", {"widget": widget, "sources": ["mail", "tasks"], "frequency": "digest"}, expect=201)
    assert made["about"] == "Any project" and follow.live_watches() is None
    desk.activate(1)
    desk.brain.context = [mail(1, "A new thread")]
    desk.brain.down = True
    desk.activate(2)
    desk.brain.down = False
    assert outbox("watch.found") == []
    desk.activate(3)
    assert len(outbox("watch.found")) == 1
    path = f"/me/watches/{made['id']}"
    assert desk.ask("hana", "PATCH", path, {"sources": []}, version=1).json()["code"] == "invalid"
    assert desk.ask("rania", "DELETE", path, version=1).json()["code"] == "not_owner"
    desk.ask("hana", "DELETE", path, version=1, expect=200)
    assert desk.post("hana", f"{path}:restore")["sources"] == ["mail", "tasks"]
    assert all_rows("SELECT 1 FROM di.lens_watches")
