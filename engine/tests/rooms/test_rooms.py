"""A discussion from opening to a closed decision, and what each step refuses."""

from datetime import date, timedelta

import pytest

from app.db import all_rows, engine
from app.platform.outbox import has_figure
from tests.rooms.conftest import COLLECTIONS, FIGURE, TOWER, outbox, without_access

DUE = (date.today() + timedelta(days=30)).isoformat()
TASK = {"title": "Call the late buyers", "owner": "layla", "due": DUE, "target": 90}


def test_two_people_hold_a_discussion_through_to_a_closed_decision_that_raises_its_task(rooms):
    room = rooms.open(title="Collections at Tréppan Tower", description="October is below plan")
    assert room["state"] == "opened" and room["scope"] == [{"domain": "receivables", "ref": TOWER}]
    assert [m["person"] for m in room["members"]] == ["hana", "rania"] and room["members"][0]["role"].endswith("opened the room")

    rooms.say("hana", room, "The broker list is behind it")
    assert rooms.room("rania", room)["unread"] == 1 and rooms.room("hana", room)["unread"] == 0
    rooms.post("rania", f"/rooms/{room['id']}:read")
    seen = rooms.room("rania", room)
    assert seen["unread"] == 0 and seen["state"] == "discussing" and seen["description"] == "October is below plan"

    proposed = rooms.propose("rania", room, tasks=[TASK])
    assert proposed["state"] == "decision_proposed" and proposed["decision"]["tasks"][0]["state"] == "proposed"
    assert any(n["id"] == f"room-{room['id']}" for n in rooms.get("hana", "/home/needs-you"))
    assert not any(n["id"] == f"room-{room['id']}" for n in rooms.get("rania", "/home/needs-you"))
    agreed = rooms.post("hana", f"/rooms/{room['id']}/decision:agree")
    assert agreed["decision"]["agreed"] == ["hana"]

    closed = rooms.close("hana", room, filedUnder={"kind": "department", "ref": "Development & Delivery"})
    assert closed["state"] == "closed" and closed["outcome"] == "decision" and closed["decision"]["recordedAt"]
    after = rooms.room("rania", room)
    raised = after["decision"]["tasks"][0]
    assert raised["state"] == "raised" and after["tasks"] == [raised["task"]]
    task = rooms.brain.tasks_by_id[raised["task"]]
    assert task.raiser_id == "hana" and task.owner_id == "layla"
    listed = rooms.get("rania", f"/rooms/{room['id']}/tasks")
    assert listed == [{"id": raised["task"], "title": TASK["title"], "state": "open", "owner": "layla", "due": DUE}]
    assert rooms.get("hana", f"/tracked-tasks/{raised['task']}")["room"] == room["id"]


def test_a_decision_needs_evidence_and_a_disagreement_its_reason(rooms):
    room = rooms.open()
    path = f"/rooms/{room['id']}/decision"
    rooms.refused("rania", "POST", path, "needs_evidence", json={"text": "Hold it", "evidence": []})
    with pytest.raises(Exception, match="check constraint"), engine().begin() as conn:
        conn.exec_driver_sql("INSERT INTO di.rooms_decisions(room_id,text,proposer,evidence) VALUES(%s,'x','rania','[]')",
                             (room["id"],))
    rooms.propose("rania", room)
    rooms.refused("hana", "POST", path, "has_decision", json={"text": "Another", "evidence": [FIGURE]})
    rooms.refused("hana", "POST", path + ":disagree", "needs_reason", json={"reason": "  "})
    rooms.refused("rania", "POST", path + ":agree", "invalid")
    said = rooms.post("hana", path + ":disagree", {"reason": "Brokers are paid on signature"})
    assert said["decision"]["disagreed"] == [{"who": "hana", "reason": "Brokers are paid on signature"}]
    changed = rooms.post("hana", path + ":agree")["decision"]
    assert changed["agreed"] == ["hana"] and changed["disagreed"] == []

    rooms.refused("hana", "POST", path + ":withdraw", "not_owner")
    gone = rooms.post("rania", path + ":withdraw")
    assert "decision" not in gone and gone["state"] == "opened"
    rooms.refused("hana", "POST", f"/rooms/{room['id']}:close", "invalid", json={"outcome": "decision"},
                  version=gone["version"])
    back = rooms.post("rania", path + ":restore")
    assert back["decision"]["agreed"] == ["hana"] and back["state"] == "decision_proposed"


def test_what_is_closed_is_kept_and_a_recorded_decision_stays_on_the_record(rooms):
    room = rooms.open()
    m = rooms.say("hana", room, "Agreed on the phone")
    rooms.propose("rania", room)
    here = f"/rooms/{room['id']}"
    rooms.refused("hana", "DELETE", here, "has_decision", version=rooms.room("hana", room)["version"])
    closed = rooms.close("hana", room)
    for who, method, path, body in (("hana", "POST", "/messages", {"text": "More"}), ("hana", "PATCH", f"/messages/{m['id']}", {"text": "x"}),
                                    ("hana", "DELETE", f"/messages/{m['id']}", None), ("rania", "POST", "/decision:withdraw", None),
                                    ("hana", "POST", "/members", {"person": "omar"}), ("hana", "DELETE", "/members/rania", None)):
        rooms.refused(who, method, here + path, "is_record", json=body)
    rooms.refused("hana", "DELETE", here, "is_record", version=closed["version"])

    opened = rooms.post("hana", here + ":reopen", version=closed["version"])
    assert opened["state"] == "discussing" and opened["decision"]["recordedAt"] and "outcome" not in opened
    rooms.refused("rania", "POST", here + "/decision:withdraw", "is_record")
    rooms.refused("hana", "DELETE", here, "is_record", version=opened["version"])
    new = rooms.propose("hana", room, "Stop the incentive")
    assert [d["text"] for d in new["recorded"]] == ["Hold the broker incentive"] and new["decision"]["text"] == "Stop the incentive"

    done = rooms.close("hana", room)
    with engine().begin() as conn:
        conn.exec_driver_sql("UPDATE di.rooms_rooms SET closed_at=now() - interval '31 days'")
    rooms.refused("hana", "POST", here + ":reopen", "is_record", version=done["version"])
    kept = rooms.post("hana", here + ":archive", version=done["version"])
    assert kept["state"] == "archived" and [r["id"] for r in rooms.get("rania", "/rooms", view="closed")] == [room["id"]]
    with engine().begin() as conn:      # the purge of what was deleted long ago never takes a record
        from app.platform import lifecycle
        conn.exec_driver_sql("UPDATE di.rooms_rooms SET deleted_at=now() - interval '40 days'")
        assert lifecycle.purge(conn)["room"] == 0


def test_a_message_is_its_authors_and_a_deleted_one_keeps_its_place(rooms):
    room = rooms.open()
    first, second = rooms.say("hana", room, "First"), rooms.say("rania", room, "Second")
    at = f"/rooms/{room['id']}/messages/{first['id']}"
    rooms.refused("rania", "PATCH", at, "not_owner", json={"text": "Mine now"})
    rooms.refused("rania", "DELETE", at, "not_owner")
    assert rooms.ask("hana", "PATCH", at, json={"text": "First, corrected"}, expect=200).json()["editedAt"]
    gone = rooms.ask("hana", "DELETE", at, expect=200).json()
    assert gone["type"] == "message" and gone["restoreUntil"]
    thread = rooms.thread("rania", room)
    assert [m["id"] for m in thread] == [first["id"], second["id"]]
    assert thread[0]["deletedAt"] and "text" not in thread[0] and "corrected" not in str(thread)
    rooms.refused("rania", "POST", at + ":restore", "not_owner")
    assert rooms.post("hana", at + ":restore")["text"] == "First, corrected"

    rooms.ask("hana", "DELETE", at, expect=200)
    with engine().begin() as conn:
        conn.exec_driver_sql("UPDATE di.rooms_messages SET deleted_at=now() - interval '31 days' WHERE deleted_at IS NOT NULL")
    assert rooms.clock("rooms.clear_deleted") == "ran"
    assert [m["id"] for m in rooms.thread("rania", room)] == [first["id"], second["id"]]
    assert all_rows("SELECT text FROM di.rooms_messages WHERE id=:m", {"m": first["id"]})[0]["text"] is None
    rooms.refused("hana", "POST", at + ":restore", "not_found")


def test_the_message_a_decision_rests_on_is_not_taken_away(rooms):
    room = rooms.open()
    widget = next(w["id"] for w in rooms.get("hana", "/widgets", limit=200) if w["kpi"] == COLLECTIONS and w["visible"])
    posted = rooms.say("hana", room, "Look", data={"widget": widget, "slice": TOWER, "mode": "snapshot"})
    said = rooms.propose("rania", room, evidence=[{"kind": "figure", "ref": posted["id"], "label": "anything"}])
    assert said["decision"]["evidence"][0]["label"].startswith("Figure posted: ")      # our words, not the browser's
    rooms.refused("hana", "DELETE", f"/rooms/{room['id']}/messages/{posted['id']}", "has_decision")


def test_titles_state_no_figure_and_a_kpis_own_name_is_not_one(rooms):
    body = {"subject": {"kind": "blank"}, "kpi": COLLECTIONS, "slice": TOWER}
    rooms.refused("hana", "POST", "/rooms", "figure_in_title", json={**body, "title": "Collections at 86%"})
    rooms.refused("hana", "POST", "/rooms", "invalid", json={**body, "title": "  "})
    label = next(k["label"] for k in rooms.get("hana", "/kpis", limit=200) if has_figure(k["label"]) and k["domain"] == "receivables")
    room = rooms.open(title=f"{label} at the Tower", members=())
    here = f"/rooms/{room['id']}"
    rooms.refused("hana", "PATCH", here, "figure_in_title", json={"title": "Down 5 points"}, version=room["version"])
    changed = rooms.ask("hana", "PATCH", here, json={"title": "Late buyers", "filedUnder": {"kind": "project", "ref": "Tréppan Tower"}},
                        version=room["version"], expect=200).json()
    assert changed["title"] == "Late buyers" and changed["filedUnder"]["ref"] == "Tréppan Tower"
    stale = rooms.refused("hana", "PATCH", here, "version_conflict", json={"title": "Again"}, version=room["version"])
    assert stale["status"] == 409
    rooms.refused("hana", "PATCH", here, "invalid", json={"filedUnder": {"kind": "department", "ref": "Nowhere"}},
                  version=changed["version"])


def test_a_room_on_the_group_is_one_definite_place(rooms):
    """Somebody who sees one company opens it on that company: "Group" would mean something else to the next reader."""
    mine = rooms.open(slice="Group", members=())
    assert mine["slice"] == "Development"
    whole = rooms.open("rania", slice="Group", members=("yusuf",))
    assert whole["slice"] == "Group"
    answer = rooms.refused("rania", "POST", f"/rooms/{whole['id']}/members", "out_of_scope", json={"person": "hana"})
    assert "Hana" in answer["detail"] and "cover" in answer["detail"]


def test_members_are_invited_removed_put_back_and_the_room_changes_hands(rooms):
    room = rooms.open(members=("rania", "omar"))
    here = f"/rooms/{room['id']}"
    rooms.refused("rania", "DELETE", here + "/members/omar", "not_owner")
    rooms.refused("hana", "DELETE", here + "/members/hana", "invalid")
    rooms.ask("hana", "DELETE", here + "/members/rania", expect=200)
    rooms.refused("rania", "GET", here, "forbidden")
    back = rooms.post("hana", here + "/members/rania:restore")
    assert [m["person"] for m in back["members"]] == ["hana", "rania", "omar"]
    rooms.refused("hana", "POST", here + ":handover", "invalid", json={"to": "yusuf"}, version=back["version"])
    given = rooms.post("hana", here + ":handover", {"to": "rania"}, version=back["version"])
    assert given["owner"] == "rania"
    rooms.refused("hana", "POST", here + ":close", "not_owner", json={"outcome": "none"}, version=given["version"])
    assert rooms.ask("omar", "DELETE", here + "/members/omar", expect=200)      # anybody but the owner may leave


def test_a_member_hands_on_a_room_only_once_its_owner_can_no_longer_open_it(rooms):
    room = rooms.open("hana")
    here = f"/rooms/{room['id']}"
    rooms.post("hana", here + "/members", {"person": "omar"})
    version = rooms.get("rania", here)["version"]
    assert "ownerAway" not in rooms.get("omar", here)
    rooms.refused("omar", "POST", here + ":handover", "not_owner", json={"to": "rania"}, version=version)
    without_access(rooms, "hana")
    assert rooms.get("omar", here)["ownerAway"] is True
    rooms.refused("yousef", "POST", here + ":handover", "forbidden", json={"to": "rania"}, version=version)
    rooms.refused("omar", "POST", here + ":handover", "invalid", json={"to": "hana"}, version=version)
    handed = rooms.post("omar", here + ":handover", {"to": "rania"}, version=version)
    assert handed["owner"] == "rania" and "ownerAway" not in handed
    rooms.refused("omar", "POST", here + ":handover", "not_owner", json={"to": "omar"}, version=version + 1)


def test_a_room_whose_owner_left_brain_can_be_handed_on_and_none_can_while_brain_is_away(rooms, monkeypatch):
    from app.modules.rooms import gate
    from app.platform.errors import DataError

    room = rooms.open("hana")
    here = f"/rooms/{room['id']}"
    rooms.post("hana", here + "/members", {"person": "omar"})
    version, real = rooms.get("rania", here)["version"], gate.person

    def away(who):
        raise DataError("data_unavailable", "Brain did not answer.")

    monkeypatch.setattr(gate, "person", away)
    assert "ownerAway" not in rooms.get("omar", here)
    rooms.refused("omar", "POST", here + ":handover", "data_unavailable", json={"to": "rania"}, version=version)
    monkeypatch.setattr(gate, "person", real)
    del rooms.brain.people_by_id["hana"]
    assert rooms.get("omar", here)["ownerAway"] is True
    assert rooms.post("omar", here + ":handover", {"to": "rania"}, version=version)["owner"] == "rania"


def test_a_repeated_request_changes_nothing_twice(rooms):
    room = rooms.open()
    path = f"/rooms/{room['id']}/messages"
    one = rooms.post("hana", path, {"text": "Once"}, key="same-key", expect=201)
    assert rooms.post("hana", path, {"text": "Once"}, key="same-key", expect=201)["id"] == one["id"]
    assert len(rooms.thread("rania", room)) == 1


def test_brain_being_away_only_delays_a_decisions_tasks(rooms, monkeypatch):
    from app.brain import BrainUnavailable

    room = rooms.open()
    rooms.propose("rania", room, tasks=[TASK])
    real = type(rooms.brain).create_task
    def away(self, *a, **k):
        raise BrainUnavailable("away")
    monkeypatch.setattr(type(rooms.brain), "create_task", away)
    rooms.close("hana", room)
    waiting = rooms.room("hana", room)["decision"]["tasks"][0]
    assert waiting["state"] == "raising" and "Brain" in waiting["problem"]
    monkeypatch.setattr(type(rooms.brain), "create_task", real)
    with engine().begin() as conn:
        conn.exec_driver_sql("UPDATE di.rooms_decision_tasks SET next_at=now()")
    assert rooms.clock("rooms.decision_tasks") == "ran" and rooms.clock("rooms.decision_tasks") == "ran"
    assert rooms.room("hana", room)["decision"]["tasks"][0]["state"] == "raised"
    assert len(rooms.brain.tasks_by_id) == 1 and next(iter(rooms.brain.tasks_by_id.values())).raiser_id == "hana"


def test_a_task_of_a_decision_is_checked_when_it_is_proposed(rooms):
    room = rooms.open()
    path = f"/rooms/{room['id']}/decision"
    for change, code in (({"title": "Reach 90%"}, "figure_in_title"), ({"due": "2020-01-01"}, "invalid"),
                         ({"owner": "nobody"}, "invalid")):
        rooms.refused("rania", "POST", path, code, json={"text": "Do it", "evidence": [FIGURE], "tasks": [{**TASK, **change}]})
    assert "decision" not in rooms.room("rania", room)


def test_closing_with_tasks_needs_one_raised_by_a_member(rooms):
    room = rooms.open()
    here = f"/rooms/{room['id']}"
    raised = {"title": "Raise collections", "kpi": COLLECTIONS, "slice": TOWER, "owner": "layla", "target": 90, "due": DUE,
              "evidence": {"what": "It reaches the plan"}, "room": room["id"]}
    rooms.post("yusuf", "/tracked-tasks", raised, expect=201)       # he is not in the room, and only names it
    assert rooms.room("hana", room)["tasks"] == []
    rooms.refused("hana", "POST", here + ":close", "invalid", json={"outcome": "tasks"}, version=rooms.room("hana", room)["version"])
    rooms.post("rania", "/tracked-tasks", raised, expect=201)
    assert len(rooms.room("hana", room)["tasks"]) == 1 and rooms.close("hana", room, "tasks")["outcome"] == "tasks"


def test_the_audit_names_what_happened_and_none_of_the_words(rooms):
    room = rooms.open(description="Cash is 12 million")
    m = rooms.say("hana", room, "We owe 14 million", evidence=[FIGURE])
    rooms.ask("hana", "PATCH", f"/rooms/{room['id']}/messages/{m['id']}", json={"text": "We owe 15 million"}, expect=200)
    rooms.propose("rania", room, "Pay 3 million")
    rooms.post("hana", f"/rooms/{room['id']}/decision:disagree", {"reason": "It is 4 million"})
    rooms.post("rania", f"/rooms/{room['id']}/decision:withdraw")
    rooms.ask("hana", "DELETE", f"/rooms/{room['id']}", version=rooms.room("hana", room)["version"], expect=200)
    rows = all_rows("SELECT action, before::text || after::text || COALESCE(reason,'') AS said FROM di.audit ORDER BY id")
    assert {"room.opened", "message.posted", "room.decision_proposed", "room.decision_disagreed", "room.deleted"} <= {
        r["action"] for r in rows}
    assert not [r for r in rows if "million" in (r["said"] or "")]
    assert rooms.post("hana", f"/rooms/{room['id']}:restore")["description"] == "Cash is 12 million"


def test_lists_show_my_rooms_and_my_departments_without_their_discussion(rooms):
    room = rooms.open("rania", members=("hana",))
    rooms.ask("rania", "PATCH", f"/rooms/{room['id']}", json={"filedUnder": {"kind": "department", "ref": "Development & Delivery"}},
              version=room["version"], expect=200)
    rooms.propose("hana", room, "Hold it at 90%")
    assert [r["id"] for r in rooms.get("hana", "/rooms", view="mine")] == [room["id"]]
    seen = rooms.get("yusuf", "/rooms", view="department")
    assert [(r["id"], r["memberCount"], r["members"]) for r in seen] == [(room["id"], 2, [])]
    assert "decision" not in seen[0] and "Hold it" not in str(seen)
    assert rooms.get("yusuf", "/rooms") == [] and rooms.get("karim", "/rooms", view="department") == []


def test_what_leaves_the_app_names_the_room_and_no_figure(rooms):
    label = next(k["label"] for k in rooms.get("hana", "/kpis", limit=200) if has_figure(k["label"]) and k["domain"] == "receivables")
    room = rooms.open(title=f"{label} at the Tower", members=("rania", "omar"))
    rooms.say("hana", room, "We are at 86%", evidence=[FIGURE])
    rooms.say("hana", room, "It is 14 million")             # held: nobody hears of it
    assert rooms.clock("rooms.notices") == "ran"
    assert {(e["type"], e["recipients"][0]) for e in outbox("room.%")} == {("room.invited", "rania"), ("room.invited", "omar")}
    with engine().begin() as conn:
        conn.exec_driver_sql("UPDATE di.rooms_messages SET shown_at=now() - interval '1 hour' WHERE NOT held")
        conn.exec_driver_sql("UPDATE di.rooms_members SET read_at=now() - interval '2 hours'")
    rooms.propose("rania", room)
    rooms.clock("rooms.notices")
    rooms.clock("rooms.notices")
    rooms.close("hana", room)
    rooms.clock("rooms.notices")
    told = {}
    for e in outbox("room.%"):
        assert not has_figure(e["text"]) and e["link"] == f"/data/rooms/{room['id']}" and len(e["recipients"]) == 1
        told.setdefault(e["type"], set()).add(e["recipients"][0])
    assert told == {"room.invited": {"rania", "omar"}, "room.messages": {"rania", "omar"}, "room.decision": {"hana", "omar"},
                    "room.closed": {"rania", "omar"}}


def test_other_screens_point_to_the_room(rooms):
    room = rooms.open()
    rooms.say("hana", room, "Look at this")
    card = rooms.get("rania", "/home/summary")["modules"]["rooms"]
    assert card["count"] == 1 and "New messages" in card["headline"]
    from app.modules.rooms import service
    from app.platform.people import actor_for_person

    rania, yusuf, karim = (actor_for_person(p) for p in ("rania", "yusuf", "karim"))
    assert service.around(rania, COLLECTIONS, TOWER) == ([{"kind": "room", "id": room["id"], "title": room["title"]}], 0)
    assert service.around(yusuf, COLLECTIONS, TOWER) == ([], 1) and service.around(karim, COLLECTIONS, TOWER) == ([], 0)
    assert service.search(rania, "treppan") and not service.search(yusuf, "treppan")
    before = service.conversations(rania, COLLECTIONS, TOWER)
    rooms.say("hana", room, "It is 14 million")             # held: nothing new to say
    assert service.conversations(rania, COLLECTIONS, TOWER) == before
