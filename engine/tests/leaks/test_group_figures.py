"""A figure of the whole group is for those who see the whole group. Somebody who sees one company of it is neither told of
it nor shown what rests on it: their own "Group" is their company's figure, and not this one.

rania and omar see the group; hana sees receivables at Development; layla and karim only track."""

import pytest

from app.db import engine
from app.modules.lens import follow
from tests.leaks.conftest import rows_text
from tests.lens.conftest import TOWER, outbox
from tests.tasks.test_tracked_tasks import raise_task

GROUP = "Group"
TITLE = "Lower what the group is owed"


@pytest.fixture
def widget(desk):
    return next(w["id"] for w in desk.get("hana", "/widgets") if w["kpi"] == "AR_OPEN" and w["type"] == "kpi")


def alert(widget, **more):
    return {"widget": widget, "slice": GROUP, "op": "above", "value": 1, "frequency": "every_load",
            "alsoTell": [], "channels": ["app"], **more}


def met(desk, *people):
    for person in people:
        desk.get(person, "/me/alerts")


def test_the_group_s_figure_and_one_company_s_are_two_figures(desk):
    desk.activate(1)
    whole = desk.get("rania", "/figures", kpi="AR_OPEN", slice=GROUP)
    part = desk.get("hana", "/figures", kpi="AR_OPEN", slice=GROUP)
    assert whole["value"] != part["value"]


def test_only_those_who_see_the_group_are_offered_a_group_alert(desk, widget):
    met(desk, "rania", "yusuf", "hana")
    able = desk.get("rania", "/me/alerts/recipients", widget=widget, slice=GROUP)
    assert "yusuf" in able and "hana" not in able
    assert "hana" in desk.get("rania", "/me/alerts/recipients", widget=widget, slice=TOWER)


def test_a_group_alert_is_not_told_to_somebody_who_sees_one_company(desk, widget):
    met(desk, "rania", "yusuf", "hana")
    desk.post("rania", "/me/alerts", alert(widget, alsoTell=["yusuf"]), expect=201)
    desk.ask("rania", "POST", "/me/alerts", alert(widget, alsoTell=["yusuf", "hana"]))
    for n in (1, 2, 3):
        desk.activate(n)
    told = {r["recipients"][0] for r in outbox("alert.met")}
    assert "yusuf" in told and "hana" not in told


def test_a_task_on_the_group_s_figure_is_not_open_to_somebody_who_sees_one_company(desk):
    desk.activate(1)
    made = raise_task(desk, "rania", kpi="AR_OPEN", target=1, direction="max", slice=GROUP, title=TITLE, owner="yusuf",
                      where="Finance operations")
    assert made["slice"] == GROUP
    here = f"/tracked-tasks/{made['id']}"
    assert desk.ask("yusuf", "GET", here, expect=200)
    assert made["id"] in {t["id"] for t in desk.get("yusuf", "/tracked-tasks")}
    assert desk.ask("hana", "GET", here).status_code == 404
    for path, asked in (("/tracked-tasks", {}), ("/evidence/tracked", {}),
                        ("/tracked-tasks/suggest", {"kpi": "AR_OPEN", "slice": GROUP})):
        assert TITLE not in desk.ask("hana", "GET", path, params=asked, expect=200).text, path


def test_a_group_task_s_verdict_is_not_told_to_somebody_who_sees_one_company(desk):
    """The state itself says whether the group's figure reached the CFO's target."""
    desk.activate(1)
    made = raise_task(desk, "rania", kpi="AR_OPEN", target=1, direction="max", slice=GROUP, title=TITLE, owner="yusuf",
                      where="Finance operations")
    desk.brain.mark(made["id"], "done")
    desk.keep_up()
    assert desk.get("yusuf", f"/tracked-tasks/{made['id']}")["state"] == "awaiting_evidence"
    assert "awaiting_evidence" not in desk.ask("hana", "GET", f"/tracked-tasks/{made['id']}").text
    for path, asked in (("/search", {"q": "owed"}), ("/signals/monday", {}), ("/home/daily", {}), ("/home/needs-you", {})):
        assert TITLE not in desk.ask("hana", "GET", path, params=asked, expect=200).text, path


def test_a_signal_on_the_whole_group_is_not_shown_to_somebody_who_sees_one_company(desk):
    desk.activate(1)
    follow.snoozes()
    whole = [s for s in desk.get("rania", "/signals") if s["slice"] == GROUP]
    assert whole, "no lens of these loads finds anything on the whole group"
    open_ = {s["id"] for s in desk.get("hana", "/signals")}
    assert not open_ & {s["id"] for s in whole}


def test_a_filtered_tile_s_alert_is_for_those_who_see_what_it_is_cut_to(desk):
    """A tile cut to one business that is asked for as "Group": the cut is part of the figure."""
    tiles = {w["id"]: w for t in desk.get("rania", "/templates") for w in t.get("own", [])}
    other = [w for w in tiles.values() if w["domain"] == "receivables"
             and desk.ask("hana", "GET", f"/widgets/{w['id']}").json().get("visible") is False]
    if not other:
        pytest.skip("no receivables tile of these templates is closed to hana")
    met(desk, "hana", "yusuf")
    for w in other:
        able = desk.get("rania", "/me/alerts/recipients", widget=w["id"], slice=GROUP)
        assert "yusuf" in able and "hana" not in able, w["title"]


def test_a_group_figure_reached_through_a_watch_stays_closed(desk):
    """Watching a task takes being able to open it."""
    desk.activate(1)
    made = raise_task(desk, "rania", kpi="AR_OPEN", target=1, direction="max", slice=GROUP, title=TITLE, owner="yusuf",
                      where="Finance operations")
    answer = desk.ask("hana", "POST", f"/tracked-tasks/{made['id']}:watch")
    assert answer.status_code == 404, answer.text
    with engine().connect():
        assert "hana" not in rows_text("SELECT watchers FROM di.tasks_links WHERE task_id=:t", {"t": made["id"]})
