"""What is said about a thing without showing it: a count, an id, a line told this morning."""

import pytest

from tests.access.conftest import as_brain
from tests.leaks.conftest import PLANTED
from tests.lens.conftest import TOWER
from tests.rooms.conftest import without_access
from tests.tasks.test_tracked_tasks import raise_task
from tests.test_lenses import drain

GROUP = "Group"
DUE = "2099-01-31"


def count(desk, who, kpi="AR_OPEN", slice_=GROUP):
    return desk.get(who, "/evidence/figure", kpi=kpi, slice=slice_)["hiddenCount"]


def test_the_group_s_tasks_and_claims_are_not_counted_for_somebody_who_sees_one_company(desk):
    desk.activate(1)
    before = count(desk, "hana")
    raise_task(desk, "rania", kpi="AR_OPEN", target=1, direction="max", slice=GROUP, title="What the group is owed",
               owner="yusuf", where="Finance operations")
    desk.post("yusuf", "/claims", {"text": f"Receivables open is above AED {PLANTED}", "kpi": "AR_OPEN"}, expect=201)
    drain()
    around = {a["kind"] for a in desk.get("yusuf", "/evidence/figure", kpi="AR_OPEN", slice=GROUP)["around"]}
    assert {"task", "case"} <= around
    assert count(desk, "hana") == before


def test_a_task_names_its_room_only_to_who_may_open_the_room(rooms):
    """omar covers the figure and is not in the room. That a discussion is behind the task is the room's to say."""
    room = rooms.open("hana", members=("rania",))
    rooms.propose("rania", room, tasks=[{"title": "Collect from the brokers", "owner": "layla", "due": DUE, "target": 95}])
    rooms.close("hana", room)
    task = rooms.room("hana", room)["tasks"][0]
    assert room["id"] in rooms.ask("rania", "GET", f"/tracked-tasks/{task}", expect=200).text
    rooms.ask("omar", "GET", f"/rooms/{room['id']}", expect=403)
    for path in (f"/tracked-tasks/{task}", "/tracked-tasks", f"/tasks/{task}", "/evidence/tracked"):
        answer = rooms.ask("omar", "GET", path, expect=200)
        assert task in answer.text and room["id"] not in answer.text, path


@pytest.mark.parametrize("change", ["removed", "narrowed"])
def test_home_stops_naming_a_room_that_is_no_longer_theirs(rooms, change):
    rooms.desk.activate(1)
    room = rooms.open("hana", members=("rania", "omar"), title="Zephyr collections")
    assert rooms.clock("rooms.notices") == "ran"
    for path in ("/home/daily", "/rooms"):
        assert "Zephyr" in rooms.ask("omar", "GET", path, expect=200).text, path
    if change == "removed":
        rooms.ask("hana", "DELETE", f"/rooms/{room['id']}/members/omar", expect=200)
    else:
        without_access(rooms, "omar")
    claims = {} if change == "removed" else {"pos": []}
    for path in ("/home/daily", "/home/needs-you", "/home/summary", "/home/followed"):
        at = f"/api/data/v1{path}"
        answer = rooms.anonymous.get(at, headers=as_brain("omar", "GET", at, **claims))
        assert answer.status_code == 200 and "Zephyr" not in answer.text, (path, answer.text)


def test_home_stops_naming_an_alert_once_its_figure_is_closed(desk, grants):
    widget = next(w["id"] for w in desk.get("hana", "/widgets") if w["kpi"] == "AR_OPEN" and w["type"] == "kpi")
    desk.post("hana", "/me/alerts", {"widget": widget, "slice": TOWER, "op": "above", "value": 1, "frequency": "every_load",
                                     "alsoTell": [], "channels": ["app"]}, expect=201)
    for n in (1, 2):
        desk.activate(n)
    # Home shows five lines, and this load's reviews fill them: the list they are chosen from is read instead.
    said = "is above its alert line"
    assert said in lines_for("hana")
    grants("recv", levels={"receivables": "none"})
    assert said not in lines_for("hana")


def lines_for(who):
    from app.modules.lens import board
    from app.platform.people import actor_for_person

    return str([i["text"] for i in board.daily(actor_for_person(who))])


def test_what_the_whole_group_holds_is_not_counted_for_somebody_who_sees_less(desk):
    """Customers, sale contracts, bank accounts and invoices of every company. /admin/loads keeps the same counts for
    those who manage the sources."""
    for path, rows in (("/api/v1/data/status", lambda a: a["quality"].get("rows")),
                       ("/api/v1/loads", lambda a: a["loads"][0].get("rows"))):
        told = {who: rows(desk.anonymous.get(path, headers=as_brain(who, "GET", path)).json())
                for who in ("rania", "hana", "yousef")}
        assert told["rania"]["sale_contracts"] > 0, path
        assert not told["hana"] and not told["yousef"], path
