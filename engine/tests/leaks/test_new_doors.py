"""Ways in that were made last: a board from a sentence without a model, a room that changes hands because its owner lost
access, and the tasks the finance pages list as waiting."""

from types import SimpleNamespace

import pytest

from app.modules.boards import design
from tests.access.conftest import as_brain
from tests.leaks.conftest import PLANTED
from tests.lens.conftest import TOWER
from tests.rooms.conftest import without_access
from tests.tasks.test_tracked_tasks import raise_task


@pytest.fixture
def by_code(desk, monkeypatch):
    monkeypatch.setattr(design, "has_model", lambda: False)
    desk.activate(1)
    return lambda who, words: desk.ask(who, "POST", "/boards:from-sentence", {"sentence": words})


def shape(answer, *words):
    """The answer with this request's own words and ids taken out: what is left is all it tells."""
    import re

    raw = answer.text
    for word in words:
        raw = raw.replace(word, "*").replace(word.capitalize(), "*")
    return re.sub(r'"(id|createdAt|updatedAt|requestId)":"[^"]*"|brd-\w+|pg-\w+|tl-\w+', "", raw)


def test_a_closed_figure_is_left_out_of_the_board_as_a_word_that_names_nothing_is(by_code):
    mine = by_code("rania", "free cash and receivables overdue")
    assert mine.status_code == 201 and "w-free-cash" in mine.text
    closed, unknown = by_code("hana", "free cash and receivables overdue"), by_code("hana", "unicorns and receivables overdue")
    assert closed.status_code == unknown.status_code == 201
    assert "w-free-cash" not in closed.text and "FREE_CASH" not in closed.text
    assert shape(closed, "free cash") == shape(unknown, "unicorns")


def test_a_place_outside_their_access_is_not_confirmed(by_code, desk):
    elsewhere = sorted(names(desk, "rania") - names(desk, "hana"))[0]
    seen = by_code("rania", f"receivables open at {elsewhere}")
    assert seen.status_code == 201, seen.text
    closed = by_code("hana", f"receivables open at {elsewhere}")
    assert closed.status_code != 201 or "AR_OPEN" not in closed.text
    assert elsewhere not in closed.text.replace(f"at {elsewhere}", ""), closed.text


def names(desk, who):
    """The companies and projects this person may name."""
    answer = desk.get(who, "/dimensions")
    return {*answer["companies"], *(p["name"] for p in answer["projects"])}


def test_a_sentence_with_a_figure_in_it_leaves_none_on_the_board(by_code):
    made = by_code("hana", f"receivables overdue, what Salma owes above AED {PLANTED} and {PLANTED} more")
    assert made.status_code == 201 and PLANTED not in made.text


def test_only_a_member_who_still_opens_the_room_hands_it_on(rooms):
    """hana owns it and loses her access. A stranger, a removed member and one who lost access too get nothing."""
    room = rooms.open("hana", members=("rania", "omar", "yusuf"))
    here = f"/rooms/{room['id']}"
    rooms.ask("rania", "DELETE", f"{here}/members/yusuf")
    rooms.ask("hana", "DELETE", f"{here}/members/yusuf", expect=200)
    without_access(rooms, "hana")
    version = rooms.get("rania", here)["version"]
    assert rooms.get("rania", here)["ownerAway"] is True
    for who, code in (("yusuf", "forbidden"), ("layla", "forbidden"), ("karim", "forbidden")):
        refused = rooms.refused(who, "POST", f"{here}:handover", code, json={"to": who}, version=version)
        assert "ownerAway" not in str(refused) and "hana" not in str(refused).lower()
    pos = [{"role": "recv", "at": "company", "ref": "co-construction"}]     # omar moves to another company
    path = f"/api/data/v1{here}:handover"
    headers = {**as_brain("omar", "POST", path, pos=pos), "Idempotency-Key": "omar-moves", "If-Match": str(version)}
    answer = rooms.anonymous.post(path, json={"to": "omar"}, headers=headers)
    assert answer.status_code == 403 and answer.json()["code"] == "out_of_scope", answer.text
    rooms.refused("rania", "POST", f"{here}:handover", "invalid", json={"to": "yusuf"}, version=version)
    assert rooms.post("rania", f"{here}:handover", {"to": "omar"}, version=version)["owner"] == "omar"


def test_a_room_handed_on_gives_the_new_owner_nothing_more_to_read(rooms):
    """What its old owner wrote and is held stays with its author."""
    room = rooms.open("hana", members=("rania", "omar"))
    rooms.say("hana", room, f"It is {PLANTED}")                     # no evidence: held
    assert PLANTED in rooms.ask("hana", "GET", f"/rooms/{room['id']}/messages", expect=200).text
    without_access(rooms, "hana")
    version = rooms.get("omar", f"/rooms/{room['id']}")["version"]
    rooms.post("omar", f"/rooms/{room['id']}:handover", {"to": "omar"}, version=version)
    assert PLANTED not in rooms.ask("omar", "GET", f"/rooms/{room['id']}/messages", expect=200).text


def test_the_finance_pages_list_no_task_that_the_tasks_page_refuses(desk):
    desk.activate(1)
    made = [raise_task(desk, "rania", kpi="AR_OPEN", target=1, direction="max", slice=s, owner="yusuf", title=t,
                       where="Finance operations") for s, t in (("Group", "What the group is owed"), (TOWER, "The tower"))]
    cash = raise_task(desk, "rania", kpi="FREE_CASH", target=10**12, direction="min", slice="Group", owner="yousef",
                      title="Hold free cash", where="Finance operations")
    for task in (*made, cash):
        desk.brain.mark(task["id"], "done")
    desk.keep_up()

    def waiting(who):
        answer = desk.anonymous.get("/api/v1/alerts", headers=as_brain(who, "GET", "/api/v1/alerts"))
        assert answer.status_code == 200
        return SimpleNamespace(raw=answer.text, tasks={t["id"]: t for t in answer.json()["tasks"]})

    assert set(waiting("rania").tasks) == {t["id"] for t in (*made, cash)}
    for who in ("hana", "karim", "layla", "yousef", "nadia", "daniel", "yusuf"):
        listed = waiting(who).tasks
        for task in (*made, cash):
            opens = desk.ask(who, "GET", f"/tracked-tasks/{task['id']}").status_code == 200
            assert opens or task["id"] not in listed, (who, task["title"])
            assert opens or task["title"] not in waiting(who).raw
    assert set(waiting("hana").tasks) == {made[1]["id"]}
    his = waiting("yousef").tasks[cash["id"]]                       # his own, on a figure closed to him
    assert his["current_value"] is None and his["target_value"] is None and his["baseline_value"] is None
