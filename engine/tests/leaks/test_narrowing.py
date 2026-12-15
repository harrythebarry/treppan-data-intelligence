"""A person whose access narrows after they were answered: the same request again, the same key again, the old file, the
old answer. Each is first shown to open while they still had the access."""

import re
from uuid import uuid4

import pytest

from tests.leaks.conftest import PLANTED, spoken
from tests.lens.conftest import TOWER
from tests.tasks.test_tracked_tasks import TASK

CLOSED = {"levels": {"receivables": "none"}}


@pytest.fixture
def widget(desk):
    return next(w["id"] for w in desk.get("hana", "/widgets") if w["kpi"] == "AR_OPEN" and w["type"] == "kpi")


def digits(value):
    return str(int(abs(float(value))))


def twice(desk, grants, path, body, expect, held, narrow=CLOSED, **more):
    """One change as hana, then the very same request once receivables are closed to her."""
    key = uuid4().hex
    first = desk.ask("hana", "POST", path, body, key=key, expect=expect, **more)
    figure = held(first.json())
    assert figure and (figure in first.text or figure in spoken(first.text))
    grants("recv", **narrow)
    again = desk.ask("hana", "POST", path, body, key=key, **more)
    assert figure not in again.text and figure not in spoken(again.text), (again.status_code, again.text[:300])


def test_a_repeated_export_does_not_hand_the_file_out_again(desk, grants):
    desk.activate(1)
    wide = next(w["id"] for w in desk.get("hana", "/widgets") if w["kpi"] == "AR_OPEN" and w["type"] != "kpi")

    def first_figure(body):
        return max(re.findall(r"\d{4,}\.\d+", body["content"]), key=len)
    twice(desk, grants, f"/widgets/{wide}:export", {}, 200, first_figure)


def test_a_repeated_raise_does_not_say_the_figure_again(desk, grants):
    desk.activate(1)
    twice(desk, grants, "/tracked-tasks", {**TASK, "kpi": "AR_OPEN", "target": int(PLANTED), "direction": "max"}, 201,
          lambda made: digits(made["atRaise"]))


def test_a_repeated_alert_does_not_say_its_value_again(desk, grants, widget):
    desk.activate(1)
    twice(desk, grants, "/me/alerts", {"widget": widget, "slice": TOWER, "op": "above", "value": int(PLANTED),
                                       "frequency": "first_load", "alsoTell": [], "channels": ["app"]}, 201,
          lambda made: PLANTED)


def test_a_task_raised_before_shows_no_number_after(desk, grants):
    desk.activate(1)
    made = desk.post("hana", "/tracked-tasks", {**TASK, "kpi": "AR_OPEN", "target": int(PLANTED), "direction": "max"},
                     expect=201)
    shown = desk.ask("hana", "GET", f"/tracked-tasks/{made['id']}", expect=200).text
    assert PLANTED in spoken(shown)
    grants("recv", **CLOSED)
    for path in (f"/tracked-tasks/{made['id']}", "/tracked-tasks", "/evidence/tracked", f"/tasks/{made['id']}",
                 f"/widgets/w-tracked-{made['id']}/data"):
        after = spoken(desk.ask("hana", "GET", path).text)
        assert PLANTED not in after and digits(made["atRaise"]) not in after, path


def test_tracking_one_figure_does_not_open_the_plan_it_is_measured_against(desk):
    """layla only tracks: a task of hers opens its own figure, and no other KPI's."""
    desk.activate(1)
    plan = desk.get("hana", "/figures", kpi="COLLECTIONS_PLAN", slice=TOWER)
    assert desk.ask("layla", "GET", "/figures", params={"kpi": "COLLECTIONS_PLAN", "slice": TOWER}).status_code == 403
    desk.post("hana", "/tracked-tasks", {**TASK, "kpi": "COLLECTIONS_ACTUAL", "target": 5, "direction": "min"}, expect=201)
    said = desk.ask("hana", "GET", "/tracked-tasks/suggest", params={"kpi": "COLLECTIONS_ACTUAL", "slice": TOWER},
                    expect=200)
    assert float(said.json()["target"]) == pytest.approx(float(plan["value"]), rel=1e-6)
    hers = desk.ask("layla", "GET", "/tracked-tasks/suggest", params={"kpi": "COLLECTIONS_ACTUAL", "slice": TOWER})
    assert digits(plan["value"]) not in spoken(hers.text), hers.text


def test_a_lens_s_goal_is_not_suggested_to_somebody_who_only_tracks(desk):
    from tests.lens.test_lenses import CARD

    desk.activate(1)
    desk.post("hana", "/lenses", {**CARD, "kpi": "AR_OPEN", "watches": {"boards": [], "kpis": ["AR_OPEN"], "tables": []},
                                  "goal": {"op": "max", "value": int(PLANTED)}}, expect=201)
    desk.post("hana", "/tracked-tasks", {**TASK, "kpi": "AR_OPEN", "target": 5, "direction": "max"}, expect=201)
    where = {"kpi": "AR_OPEN", "slice": TOWER}
    assert PLANTED in spoken(desk.ask("hana", "GET", "/tracked-tasks/suggest", params=where, expect=200).text)
    assert desk.ask("layla", "GET", "/tracked-tasks/suggest", params=where, expect=200)      # her own figure, so she may
    assert PLANTED not in spoken(desk.ask("layla", "GET", "/tracked-tasks/suggest", params=where).text)
