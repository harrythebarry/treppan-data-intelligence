"""The CFO works on the whole group's receivables: a task, a claim, a room, an answer, an alert, a file. hana sees
receivables at Development and asks the same screens. "Group" means her company to her, and the CFO's group to the CFO:
nothing that rests on the CFO's is hers to read, on any path the app serves."""

from datetime import date, timedelta

import pytest

from app.modules.boards import tiles
from tests.access.conftest import as_brain
from tests.leaks.conftest import PLANTED
from tests.leaks.reading import everything, told
from tests.lens.conftest import TOWER
from tests.tasks.test_tracked_tasks import raise_task
from tests.test_lenses import drain

WORD = "Zephyr"
GROUP = "Group"
SAID = f"{WORD}: the group is owed {PLANTED}"
AT = {"kpi": "AR_OPEN", "slice": GROUP}
LATER = (date.today() + timedelta(days=30)).isoformat()


def digits(value):
    return f"{float(value):.2f}".rstrip("0").rstrip(".")


@pytest.fixture
def world(rooms):
    """(the ids of what rania made, the words and figures that are hers)"""
    desk = rooms
    tiles.forget_library()
    desk.activate(1)
    for who in ("rania", "yusuf", "omar", "hana", "karim", "layla", "yousef", "nadia"):
        desk.ask(who, "GET", "/access/me", expect=200)
    ids = {"kpi": ["AR_OPEN"], "slice": [GROUP], "word": [WORD], "label": ["Receivables"],
           "load": [str(desk.loads[0]["id"])], "domain": ["receivables"], "person": ["rania"]}
    value = desk.get("rania", "/figures", **AT)["value"]
    widget = next(w["id"] for w in desk.get("rania", "/widgets", limit=200) if w["kpi"] == "AR_OPEN" and w["type"] == "kpi")
    ids["widget"] = [widget]
    task = raise_task(desk, "rania", kpi="AR_OPEN", target=int(PLANTED), direction="max", slice=GROUP,
                      title=f"{WORD} what the group is owed", owner="yusuf", where="Finance operations")
    ids["task"], ids["link"] = [task["id"]], [task["link"]]
    ids["widget"].append(f"w-tracked-{task['id']}")
    case = desk.post("rania", "/claims", {"text": f"{WORD}: receivables open is above AED {PLANTED}", "kpi": "AR_OPEN"},
                     expect=201)
    ids["case"] = [case["id"]]
    room = desk.post("rania", "/rooms", {"title": f"{WORD} receivables", "description": SAID, **AT,
                                         "subject": {"kind": "blank"}}, expect=201)
    ids["room"] = [room["id"]]
    for who in ("yusuf", "omar"):
        desk.post("rania", f"/rooms/{room['id']}/members", {"person": who})
    message = desk.say("rania", room, SAID, evidence=[{"kind": "figure", "ref": "AR_OPEN", "slice": GROUP}])
    ids["message"] = [message["id"]]
    desk.propose("rania", room, f"{WORD}: hold at {PLANTED}", evidence=[{"kind": "figure", "ref": "AR_OPEN", "slice": GROUP}])
    answer = desk.post("rania", "/ask", {"question": "What is receivables open?"})
    ids["answer"] = [answer["id"]]
    desk.post("rania", "/me/alerts", {"widget": widget, "slice": GROUP, "op": "above", "value": int(PLANTED),
                                      "frequency": "first_load", "alsoTell": [], "channels": ["app"]}, expect=201)
    pack = desk.post("rania", "/evidence-packs", {"type": "figure", **AT}, expect=202)
    ids["pack"] = [pack["id"]]
    board = desk.post("rania", "/boards", {"title": f"{WORD} board", "widgets": [widget]}, expect=201)
    ids["board"] = [board["id"]]
    ids["signal"] = [s["id"] for s in desk.get("rania", "/signals")
                     if s["slice"] == GROUP or "Development" not in s["slice"]][:6]
    drain()
    # Done in Brain while its figure has not followed: the finance pages and the brief list it as waiting.
    desk.brain.mark(task["id"], "done")
    desk.keep_up()
    desk.clock("evidence.cases")
    brief = desk.anonymous.post("/api/v1/briefs/daily", json={}, headers=as_brain("rania", "POST", "/api/v1/briefs/daily"))
    assert brief.status_code in (200, 202), brief.text
    drain()
    return desk, ids, (WORD, PLANTED, digits(value))


def test_what_the_cfo_made_is_there_for_the_cfo_on_every_kind_of_path(world):
    desk, ids, marks = world
    read = everything(desk, "rania", ids)
    for mark in marks:
        assert told(read, mark), mark
    for kind in ("tracked-tasks", "cases", "rooms", "ask/answers", "search", "me/alerts", "boards", "alerts",
                 "briefs/today", "home/needs-you", "evidence/figure", "tasks"):
        assert [p for p in told(read, *marks) if f"/{kind}" in p], kind


@pytest.mark.parametrize("who", ["hana", "karim", "layla", "yousef", "daniel"])
def test_nothing_of_the_group_reaches_somebody_who_does_not_see_the_group(world, who):
    desk, ids, marks = world
    found = told(everything(desk, who, ids), *marks)
    assert found == []


def test_the_data_administrator_reads_names_and_no_figure(world):
    """The audit and the list of boards name what was made. A name holds no figure."""
    desk, ids, marks = world
    read = everything(desk, "nadia", ids)
    assert told(read, WORD) and told(read, *marks[1:]) == []


def test_hana_reads_her_own_company_on_the_same_paths(world):
    """So the check above did not pass because everything was refused."""
    desk, ids, marks = world
    read = everything(desk, "hana", ids)
    own = digits(desk.get("hana", "/figures", **AT)["value"])
    assert own != marks[2] and told(read, own)
    assert sum(status == 200 for status, _ in read.values()) > 60
    assert desk.ask("hana", "GET", "/figures", params={"kpi": "AR_OPEN", "slice": TOWER}, expect=200)


def test_a_member_whose_access_narrows_to_one_company_loses_all_of_it(world, grants):
    desk, ids, marks = world
    assert told(everything(desk, "omar", ids), *marks)
    grants("fc", levels={"receivables": "none"})
    read = everything(desk, "omar", ids)
    assert told(read, *marks[1:]) == []
    # A task tied to a figure closed to them is not there, whatever their role at the group. A claim keeps its words
    # without its figures, and the list, the search and the case say the same of it.
    task = f"{WORD} what the group is owed"
    assert told(read, task, ids["task"][0]) == []
    for path in (f"/tasks/{ids['task'][0]}", f"/tracked-tasks/{ids['task'][0]}"):
        desk.ask("omar", "GET", path, expect=404)
    masked = f"“{WORD}: receivables open is above” (its figures are outside your data access)"
    listed = {c["id"]: c["subject"] for c in desk.get("omar", "/cases", queue="all")}
    found = {c["id"]: c["title"] for c in desk.get("omar", "/search", q=WORD) if c["type"] == "case"}
    assert listed[ids["case"][0]] == masked == desk.get("omar", f"/cases/{ids['case'][0]}")["subject"]
    assert found == {ids["case"][0]: masked}
    assert [p for p in told(read, WORD) if not any(e in p for e in ("/cases", "/search", "/evidence/figure"))] == []


def test_a_task_tied_to_no_figure_stays_open_to_a_role_at_the_group(ev, grants):
    """The other half of the rule: what is closed is the figure's task, not Evidence."""
    plain, tied = ev.plain_task(), ev.raised()["id"]
    ev.desk.ask("hana", "GET", f"/tasks/{plain}", expect=200)
    ev.done(plain)
    ev.desk.post("hana", f"/tasks/{plain}:check")
    both = {t["id"] for t in ev.get("rania", "/tasks")}
    assert {plain, tied} <= both
    grants("cfo", levels={"receivables": "none"})
    assert {t["id"] for t in ev.get("rania", "/tasks")} == both - {tied}
    ev.ask("rania", "GET", f"/tasks/{plain}", expect=200)
    ev.ask("rania", "GET", f"/tasks/{tied}", expect=404)


def test_a_preview_gives_the_data_administrator_no_figure(desk):
    """nadia administers access and reads no figure. Looking at the product as the CFO is not the CFO's access."""
    desk.activate(1)
    value, told = digits(desk.get("rania", "/figures", **AT)["value"]), {}
    for path, params in (("/figures", AT), ("/figures/transactions", AT), ("/evidence/figure", AT), ("/home/summary", {})):
        full, answers = "/api/data/v1" + path, []
        for more in ({}, {"X-Data-Preview-As": "cfo"}):
            answer = desk.anonymous.get(full, params=params, headers=as_brain("nadia", "GET", full) | more)
            if answer.status_code not in (200, 403):        # a 401 or a 422 would prove nothing
                raise RuntimeError((path, answer.status_code, answer.text[:200]))
            answers.append(answer)
        assert value not in answers[0].text
        told[path] = answers[1].status_code == 200 and (value in answers[1].text or '"headline":{"kpi"' in answers[1].text)
    assert not any(told.values()), told


def test_the_data_administrator_previewing_the_cfo_reads_the_screens_and_no_figure(world):
    """Every path, as the CFO's role: the parts are the role's, so more of them open, and the figures stay shut."""
    desk, ids, marks = world
    own, shown = everything(desk, "nadia", ids), everything(desk, "nadia", ids, preview="cfo")
    opened = {p for p in shown if shown[p][0] == 200} - {p for p in own if own[p][0] == 200}
    assert "/api/data/v1/boards {'limit': 200}" in opened
    assert told(shown, *marks[1:]) == []
    # The same preview by somebody who covers the role shows what the role sees.
    assert told(everything(desk, "rania", ids, preview="ceo"), marks[2])
