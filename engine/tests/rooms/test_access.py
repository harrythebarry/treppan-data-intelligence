"""Who may read a room, by every path: somebody outside, somebody removed, and somebody whose access narrowed, each next to
a member who reads it. And what each member gets of a thing that rests on more than the room's figure."""

import asyncio
import json
from datetime import UTC, datetime, timedelta

import pytest

from app.db import all_rows, engine
from app.modules.rooms import feed, service
from app.platform.errors import DataError
from app.platform.people import actor_for_person
from tests.rooms.conftest import COLLECTIONS, FIGURE, TOWER, without_access

SECRET = "The broker owes us 41 million"
DUE = "2099-01-01"


def said(*parts):
    """What an answer says, without its ids and times: a short number turns up in those by chance."""
    return json.dumps([{k: v for k, v in p.items() if k not in ("id", "room", "at")} if isinstance(p, dict) else p for p in parts])


def every_path(room, message):
    """(method, path, body) of every route into one room."""
    r, m = f"/rooms/{room}", f"/rooms/{room}/messages/{message}"
    return [("GET", r, None), ("GET", r + "/messages", None), ("GET", r + "/tasks", None), ("GET", r + "/pre-read", None),
            ("GET", r + "/events", None), ("PATCH", r, {"title": "Mine"}), ("DELETE", r, None), ("POST", r + ":read", None),
            ("POST", r + ":handover", {"to": "rania"}), ("POST", r + ":close", {"outcome": "none"}), ("POST", r + ":reopen", None),
            ("POST", r + ":archive", None), ("POST", r + "/members", {"person": "omar"}), ("DELETE", r + "/members/rania", None),
            ("POST", r + "/members/rania:restore", None), ("POST", r + "/messages", {"text": "Hello"}),
            ("PATCH", m, {"text": "Hello"}), ("DELETE", m, None), ("POST", m + ":restore", None),
            ("POST", m + "/evidence", {"evidence": [FIGURE]}), ("POST", m + ":check", None),
            ("POST", r + "/decision", {"text": "Hold", "evidence": [FIGURE]}), ("POST", r + "/decision:agree", None),
            ("POST", r + "/decision:disagree", {"reason": "No"}), ("POST", r + "/decision:withdraw", None),
            ("POST", r + "/decision:restore", None),
            ("PUT", r + "/meeting", {"series": "ser-weekly", "meetsAt": "2099-01-01T09:00:00Z"}), ("DELETE", r + "/meeting", None)]


def test_the_list_of_paths_is_every_route_into_a_room():
    from app.modules.rooms.router import router

    served = {(method, route.path) for route in router.routes for method in route.methods if "{room_id}" in route.path}
    assert len(every_path("r", "m")) == len(served) - 1      # and POST /rooms/{id}:restore, its owner's, after a delete


@pytest.fixture
def held(rooms):
    """A room between hana and rania with words and a decision."""
    room = rooms.open(description=SECRET)
    message = rooms.say("hana", room, SECRET, evidence=[FIGURE])
    rooms.propose("rania", room, SECRET)
    return room, message


def refused_everywhere(rooms, who, room, message, code):
    for method, path, body in every_path(room["id"], message["id"]):
        answer = rooms.ask(who, method, path, json=body, version=1 if method != "GET" else None)
        assert answer.status_code == 403 and answer.json()["code"] == code, (method, path, answer.text)
        assert "41 million" not in answer.text and "Collections at" not in answer.text
    actor = actor_for_person(who)
    for ask in (lambda: service.ask_context(actor, room["id"]), lambda: service.decision_record(actor, room["id"]),
                lambda: service.statement(actor, room["id"], message["id"])):
        with pytest.raises(DataError) as error:
            ask()
        assert error.value.code == code
    assert service.search(actor, "collections") == [] and service.conversations(actor, COLLECTIONS, None) == []
    assert service.home_card(actor)["count"] == 0 and service.home_needs(actor) == []
    assert rooms.get(who, "/rooms") == []


def test_a_person_outside_the_room_reads_it_by_no_path(rooms, held):
    room, message = held
    refused_everywhere(rooms, "yusuf", room, message, "forbidden")      # covers the place, and was not invited
    refused_everywhere(rooms, "layla", room, message, "forbidden")      # only tracks the figure
    for method, path, body in every_path(room["id"], message["id"]):    # holds no rooms part at all
        assert rooms.ask("yousef", method, path, json=body, version=1).status_code == 403
    assert rooms.room("rania", room)["description"] == SECRET and rooms.thread("rania", room)[0]["text"] == SECRET


def test_a_removed_member_reads_it_by_no_path(rooms, held):
    room, message = held
    rooms.ask("hana", "DELETE", f"/rooms/{room['id']}/members/rania", expect=200)
    refused_everywhere(rooms, "rania", room, message, "forbidden")
    assert rooms.thread("hana", room)[0]["text"] == SECRET
    rooms.clock("rooms.notices")
    assert all_rows("SELECT * FROM di.outbox WHERE type LIKE 'room.%'  AND recipients ? 'rania'") == []


def test_membership_opens_nothing_once_the_access_narrows(rooms, held):
    """hana is still a member, and opened the room herself."""
    room, message = held
    hana = {"pos": [{"role": "lead", "at": "project", "ref": "prj-trt"}]}
    from tests.lens.conftest import D, as_brain

    for method, path, _ in [p for p in every_path(room["id"], message["id"]) if p[0] == "GET"]:
        answer = rooms.anonymous.request(method, D + path, headers=as_brain("hana", method, D + path, **hana))
        assert answer.status_code == 403 and answer.json()["code"] == "out_of_scope", (path, answer.text)
    without_access(rooms, "hana")
    rooms.clock("rooms.notices")
    assert all_rows("SELECT * FROM di.outbox WHERE type LIKE 'room.%' AND recipients ? 'hana'") == []
    assert rooms.thread("rania", room)[0]["text"] == SECRET


def test_nobody_outside_the_scope_can_be_invited(rooms):
    room = rooms.open(members=())
    for person in ("karim", "layla", "yousef"):
        answer = rooms.refused("hana", "POST", f"/rooms/{room['id']}/members", "out_of_scope", json={"person": person})
        assert "access" in answer["detail"]
    rooms.refused("hana", "POST", f"/rooms/{room['id']}/members", "invalid", json={"person": "nobody"})
    assert [m["person"] for m in rooms.room("hana", room)["members"]] == ["hana"]
    for person in ("karim", "yousef"):
        answer = rooms.ask(person, "POST", "/rooms", json={"title": "Mine", "subject": {"kind": "blank"}, "kpi": COLLECTIONS,
                                                           "slice": TOWER})
        assert answer.status_code == 403
    rooms.refused("rania", "GET", "/rooms/room-none", "not_found")


def test_somebody_removed_is_put_back_only_if_their_access_still_covers_it(rooms):
    room = rooms.open(members=("rania", "omar"))
    rooms.ask("hana", "DELETE", f"/rooms/{room['id']}/members/omar", expect=200)
    without_access(rooms, "omar")
    rooms.refused("hana", "POST", f"/rooms/{room['id']}/members/omar:restore", "out_of_scope")


# -- what is in the room --------------------------------------------------------------------------------
def test_a_held_message_is_seen_by_its_author_until_it_has_evidence(rooms):
    room = rooms.open()
    said = rooms.say("hana", room, SECRET)
    assert said["held"] and said["text"] == SECRET
    other = rooms.thread("rania", room)[0]
    assert other == {"id": said["id"], "room": room["id"], "author": "hana", "at": said["at"], "evidence": [], "held": True}
    assert rooms.room("rania", room)["unread"] == 0
    at = f"/rooms/{room['id']}/messages/{said['id']}"
    rooms.refused("rania", "POST", at + "/evidence", "not_owner", json={"evidence": [FIGURE]})
    rooms.refused("hana", "POST", at + "/evidence", "needs_evidence", json={"evidence": []})
    assert "held" not in rooms.post("hana", at + "/evidence", {"evidence": [FIGURE]})
    other = rooms.thread("rania", room)[0]
    assert other["text"] == SECRET and other["evidence"][0]["label"] == "The shared chart"
    assert rooms.room("rania", room)["unread"] == 1
    again = rooms.ask("hana", "PATCH", at, json={"text": "They owe us 55 million"}, expect=200).json()
    assert again["held"] and "text" not in rooms.thread("rania", room)[0]      # its evidence was for the other figure


def test_evidence_is_something_its_author_can_open(rooms):
    room = rooms.open()
    path = f"/rooms/{room['id']}/messages"
    for evidence, code in (({"kind": "figure", "ref": "FREE_CASH"}, "out_of_scope"),
                           ({"kind": "transactions", "ref": "CASH_BALANCE"}, "out_of_scope"),
                           ({"kind": "figure", "ref": "MADE_UP"}, "not_found"),
                           ({"kind": "case", "ref": "case-none"}, "not_found")):
        rooms.refused("hana", "POST", path, code, json={"text": "It is 5 million", "evidence": [evidence]})
    forged = {"route": "certified", "title": "Cash", "value": "AED 9m", "note": ""}
    rooms.refused("hana", "POST", path, "invalid", json={"card": forged})
    assert rooms.thread("hana", room) == []


def test_a_figure_from_elsewhere_is_not_shown_to_a_member_who_could_not_open_it(rooms):
    """rania puts free cash, the group, in a room with hana, who sees receivables at one company."""
    room = rooms.open()
    widget = next(w["id"] for w in rooms.get("rania", "/widgets", limit=200) if w["kpi"] == "FREE_CASH" and w["type"] == "kpi")
    posted = rooms.say("rania", room, "Cash is 40 million", data={"widget": widget, "mode": "snapshot"})
    value = posted["data"]["values"]["value"]
    assert value == pytest.approx(rooms.get("rania", "/figures", kpi="FREE_CASH", slice="Group")["value"])
    rooms.say("rania", room, "It moved", evidence=[{"kind": "figure", "ref": "FREE_CASH", "slice": "Group", "label": "AED 40m"}])
    first, second = rooms.thread("hana", room)
    assert first["textHidden"] and "text" not in first and first["data"]["title"] == "A figure outside your data access"
    assert "values" not in first["data"] and first["data"]["kpi"] == ""
    assert second["text"] == "It moved" and second["evidence"] == [
        {"kind": "figure", "ref": "", "label": "Evidence outside your data access", "hidden": True}]
    assert "FREE_CASH" not in json.dumps([first, second]) and "40" not in said(first["data"]["title"], second)
    rooms.propose("rania", room, "Keep 40 million back", evidence=[{"kind": "figure", "ref": posted["id"]}])
    decision = rooms.room("hana", room)["decision"]
    assert decision["textHidden"] and decision["text"] == "" and decision["evidence"][0]["hidden"]
    assert rooms.room("rania", room)["decision"]["text"] == "Keep 40 million back"


def test_an_answer_card_is_posted_by_its_id_and_cut_for_each_reader(rooms, monkeypatch):
    import sys
    from types import ModuleType

    asked = ModuleType("app.modules.ask.service")

    def card_for_room(actor, answer_id):
        if (actor.id, answer_id) != ("rania", "ans-cash"):
            raise DataError("not_found", "No such answer.")
        return {"card": {"route": "certified", "title": "Free cash", "value": "AED 40.0m", "note": "Now"}, "reads": {"cash": "*"}}

    asked.card_for_room = card_for_room
    monkeypatch.setitem(sys.modules, "app.modules.ask.service", asked)
    import app.modules.ask as package
    monkeypatch.setattr(package, "service", asked, raising=False)
    room = rooms.open(members=("rania", "omar"))
    rooms.refused("hana", "POST", f"/rooms/{room['id']}/messages", "not_found", json={"answer": "ans-cash"})
    posted = rooms.say("rania", room, answer="ans-cash")
    assert posted["card"]["value"] == "AED 40.0m"
    assert rooms.thread("omar", room)[0]["card"] == posted["card"]
    seen = rooms.thread("hana", room)[0]
    assert seen["cardHidden"] and "card" not in seen and "40" not in said(seen)
    rooms.refused("hana", "POST", f"/rooms/{room['id']}/messages", "out_of_scope",
                  json={"text": "So it is 40 million", "evidence": [{"kind": "answer", "ref": posted["id"]}]})


def test_snapshots_stay_on_their_load_and_live_figures_follow_until_they_run_out(rooms):
    rooms.activate(1)
    room = rooms.open()
    widget = next(w["id"] for w in rooms.get("hana", "/widgets", limit=200) if w["kpi"] == COLLECTIONS and w["visible"])
    now = lambda: rooms.get("hana", "/figures", kpi=COLLECTIONS, slice=TOWER)["value"]  # noqa: E731
    first = now()
    rooms.say("hana", room, data={"widget": widget, "slice": TOWER, "mode": "snapshot"})
    live = rooms.say("hana", room, data={"widget": widget, "slice": TOWER, "mode": "live", "days": 7})
    rooms.refused("hana", "POST", f"/rooms/{room['id']}/messages", "invalid",
                  json={"data": {"widget": widget, "slice": TOWER, "mode": "live"}})
    rooms.activate(2)
    second = now()
    assert second != first
    a, b = rooms.thread("rania", room)
    assert (a["data"]["status"], a["data"]["values"]["value"]) == ("snapshot", first)
    assert (b["data"]["status"], b["data"]["values"]["value"]) == ("live", second)
    with engine().begin() as conn:
        conn.exec_driver_sql("UPDATE di.rooms_messages SET data=jsonb_set(data,'{until}',to_jsonb(now() - interval '1 minute')) "
                             "WHERE id=%s", (live["id"],))
    rooms.clock("rooms.live_figures")
    rooms.activate(3)
    last = rooms.thread("rania", room)[1]["data"]
    assert (last["status"], last["values"]["value"]) == ("expired", second) and now() != second
    for kept in all_rows("SELECT data FROM di.rooms_messages WHERE data IS NOT NULL"):      # which figure, never its value
        assert set(kept["data"]) <= {"widget", "kpi", "slice", "title", "mode", "load", "reads", "days", "until", "last_load"}
        assert [v for v in kept["data"].values() if isinstance(v, int | float)] in ([], [7])


# -- the live feed --------------------------------------------------------------------------------------
@pytest.fixture
def quick(monkeypatch):
    from app.modules.rooms.settings import RoomsSettings

    cfg = RoomsSettings(feed_look_seconds=0.05, feed_beat_seconds=0.2, feed_life_seconds=5)
    monkeypatch.setattr(feed, "rooms_settings", lambda: cfg)
    return cfg


async def follow(person, room, steps):
    """The feed of one person: run each step after an event, and answer everything that came until it ended."""
    came, stream, steps = [], feed.stream(person, room["id"]), list(steps)
    async for chunk in stream:
        if chunk.startswith(":"):
            continue
        name, data = chunk.strip().split("\n")
        came.append((name[7:], json.loads(data[6:])))
        if steps:
            await asyncio.to_thread(steps.pop(0))
        elif name != "event: end":
            break
    await stream.aclose()
    return came


def test_the_feed_says_that_something_changed_and_never_what(rooms, quick):
    room = rooms.open()
    came = asyncio.run(follow("rania", room, [lambda: rooms.say("hana", room, SECRET, evidence=[FIGURE]),
                                              lambda: rooms.propose("hana", room, SECRET), lambda: rooms.activate(1)]))
    assert [name for name, _ in came] == ["open", "change", "change", "change"]
    assert all(set(data) == {"seq"} for _, data in came) and came[0][1]["seq"] < came[1][1]["seq"] < came[2][1]["seq"]


def test_the_feed_ends_for_who_is_removed_while_the_others_go_on(rooms, quick):
    room = rooms.open()

    async def both():
        return await asyncio.gather(
            follow("rania", room, [lambda: rooms.ask("hana", "DELETE", f"/rooms/{room['id']}/members/rania", expect=200)]),
            follow("hana", room, [lambda: None]))
    gone, stays = asyncio.run(both())
    assert [name for name, _ in gone] == ["open", "end"] and gone[-1][1] == {"reason": "removed"}
    assert [name for name, _ in stays] == ["open", "change"]


def test_the_feed_ends_on_the_next_beat_when_the_access_narrows_with_nothing_said(rooms, quick):
    room = rooms.open()
    came = asyncio.run(follow("rania", room, [lambda: without_access(rooms, "rania")]))
    assert came[-1] == ("end", {"reason": "access"}) and len(came) == 2


def test_the_feed_ends_when_the_room_is_deleted_or_brain_cannot_be_asked(rooms, quick):
    room = rooms.open()
    came = asyncio.run(follow("rania", room, [lambda: setattr(rooms.brain, "down", True)]))
    assert came[-1] == ("end", {"reason": "unavailable"})
    rooms.brain.down = False
    came = asyncio.run(follow("rania", room, [lambda: rooms.ask("hana", "DELETE", f"/rooms/{room['id']}", expect=200,
                                                                version=rooms.room("hana", room)["version"])]))
    assert came[-1] == ("end", {"reason": "deleted"})


def test_the_feed_over_http_is_a_stream_that_is_not_kept(rooms, quick, monkeypatch):
    quick.feed_life_seconds = 0.2
    room = rooms.open()
    answer = rooms.ask("rania", "GET", f"/rooms/{room['id']}/events", expect=200)
    assert answer.headers["content-type"].startswith("text/event-stream") and answer.headers["cache-control"] == "no-cache"
    assert "event: open" in answer.text and '"reason": "time"' in answer.text


# -- on a meeting -------------------------------------------------------------------------------------------
def test_the_pre_read_is_cut_two_hours_before_and_drawn_for_each_reader(rooms):
    rooms.activate(1)
    room = rooms.open()
    here = f"/rooms/{room['id']}"
    assert rooms.get("hana", "/rooms/meeting-series") == [{"id": "ser-weekly", "name": "Collections weekly"}]
    soon = (datetime.now(UTC) + timedelta(hours=3)).isoformat()
    for body, code in (({"series": "ser-other", "meetsAt": soon}, "not_found"),
                       ({"series": "ser-weekly", "meetsAt": "2020-01-01T09:00:00Z"}, "invalid")):
        rooms.refused("hana", "PUT", here + "/meeting", code, json=body, version=rooms.room("hana", room)["version"])
    rooms.refused("rania", "PUT", here + "/meeting", "not_owner", json={"series": "ser-weekly", "meetsAt": soon}, version=1)
    on = rooms.ask("hana", "PUT", here + "/meeting", json={"series": "ser-weekly", "meetsAt": soon, "everyDays": 7},
                   version=rooms.room("hana", room)["version"], expect=200).json()
    assert on["meeting"]["name"] == "Collections weekly" and on["meeting"]["everyDays"] == 7
    rooms.say("hana", room, SECRET, evidence=[FIGURE])
    rooms.say("hana", room, "Held at 99 million")
    rooms.clock("rooms.pre_reads")
    rooms.refused("rania", "GET", here + "/pre-read", "not_found")

    def pass_time(hours):
        with engine().begin() as conn:
            conn.exec_driver_sql("UPDATE di.rooms_rooms SET meets_at=meets_at - make_interval(mins => %s)", (int(hours * 60),))
            conn.exec_driver_sql("UPDATE di.rooms_prereads SET meets_at=meets_at - make_interval(mins => %s)", (int(hours * 60),))
        rooms.clock("rooms.pre_reads")
    pass_time(1.5)
    rooms.activate(2)
    rooms.say("rania", room, "After the cut")
    ready = rooms.ask("rania", "GET", here + "/pre-read", expect=200).json()
    shown = rooms.ask("rania", "GET", here, expect=200).json()
    assert shown["preReadFor"] == shown["meeting"]["meetsAt"]
    assert [m["text"] for m in ready["messages"]] == [SECRET] and ready["load"]["id"] == str(rooms.loads[0]["id"])
    assert ready["figure"]["value"] != rooms.get("rania", "/figures", kpi=COLLECTIONS, slice=TOWER)["value"]
    rooms.clock("rooms.notices")
    assert len(all_rows("SELECT * FROM di.outbox WHERE type='room.preread'")) == 2
    pass_time(2)
    ahead = datetime.fromisoformat(rooms.room("hana", room)["meeting"]["meetsAt"])
    assert timedelta(days=6) < ahead - datetime.now(UTC) < timedelta(days=7)
    rooms.refused("yusuf", "GET", here + "/pre-read", "forbidden")


def test_what_a_decision_rests_on_is_for_the_server_only_and_unknown_is_not_nothing(rooms):
    room = rooms.open("hana", ("rania",))
    rooms.propose("hana", room)
    reads = service.decision_record(actor_for_person("hana"), room["id"])["decision"]["reads"]
    assert set(reads) == {"receivables"} and reads["receivables"]
    for who, method, path in (("rania", "GET", f"/rooms/{room['id']}"), ("rania", "GET", "/rooms")):
        assert '"reads"' not in rooms.ask(who, method, path, expect=200).text
    document = {"kind": "document", "ref": "minutes", "label": "Board minutes"}
    for evidence in ((document,), (FIGURE, document)):
        rooms.ask("hana", "POST", f"/rooms/{room['id']}/decision:withdraw", expect=200)
        rooms.propose("hana", room, evidence=evidence)
        assert service.decision_record(actor_for_person("rania"), room["id"])["decision"]["reads"] is None


def test_a_statement_is_read_while_another_transaction_holds_its_room(rooms, held):
    room, message = held
    hana = actor_for_person("hana")
    with engine().begin() as conn:
        service.link_case(conn, hana, room["id"], message["id"], "case-1")
        assert service.statement(hana, room["id"], message["id"])["text"] == SECRET
    rooms.close("hana", room, "none")
    assert service.statement(hana, room["id"], message["id"])["text"] == SECRET
    with pytest.raises(DataError) as error, engine().begin() as conn:
        service.link_case(conn, hana, room["id"], message["id"], "case-2")
    assert error.value.code == "is_record"


def test_may_open_answers_for_many_rooms_from_membership_and_access_as_they_are_now(rooms, held):
    here, _ = held
    other, gone = rooms.open("hana", ()), rooms.open("hana", ("rania",))
    rooms.ask("hana", "DELETE", f"/rooms/{gone['id']}", version=rooms.room("hana", gone)["version"], expect=200)
    asked = [here["id"], other["id"], gone["id"], "room-none", ""]

    def opens(who):
        return service.may_open(actor_for_person(who), asked)
    assert opens("hana") == {here["id"], other["id"]} and opens("rania") == {here["id"]}
    assert opens("yusuf") == opens("layla") == opens("yousef") == set() == service.may_open(actor_for_person("hana"), [])
    rooms.ask("hana", "DELETE", f"/rooms/{here['id']}/members/rania", expect=200)
    assert opens("rania") == set() and opens("hana") == {here["id"], other["id"]}
    without_access(rooms, "hana")       # still the owner and a member, and no longer covers the figure
    assert opens("hana") == set()


def test_may_read_is_what_the_thread_shows_for_every_reason_words_are_kept_back(rooms, held, monkeypatch):
    """Each message is here for one reason, next to somebody who reads it. rania is the CFO; hana sees receivables."""
    from sqlalchemy import event

    from app.modules.rooms import thread

    room, plain = held
    at = f"/rooms/{room['id']}/messages"
    waiting = rooms.say("hana", room, "They owe 12 million")
    cash = rooms.say("rania", room, "Cash is 40 million", evidence=[{"kind": "figure", "ref": "FREE_CASH", "slice": "Group"}])
    monkeypatch.setattr(thread, "case_for", lambda actor, case: {"id": case} if actor.id == "rania" else None)
    case = rooms.say("rania", room, "The case says 7 million", evidence=[{"kind": "case", "ref": "case-1"}])
    words = rooms.say("rania", room, "See the case", evidence=[{"kind": "case", "ref": "case-1"}])
    gone = rooms.say("hana", room, "Never mind")
    rooms.ask("hana", "DELETE", f"{at}/{gone['id']}", expect=200)
    every = {"plain": plain, "waiting": waiting, "cash": cash, "case": case, "words": words, "gone": gone}
    names = {(room["id"], m["id"]): name for name, m in every.items()}
    asked = [*names, (room["id"], "msg-none"), ("room-none", plain["id"]), (rooms.open("hana", ())["id"], plain["id"]), ("", "")]

    def reads(who):
        return {names[p] for p in service.may_read(actor_for_person(who), asked)}

    def shown(who):
        return {names[(room["id"], m["id"])] for m in rooms.thread(who, room) if "text" in m}
    assert reads("hana") == shown("hana") == {"plain", "waiting", "words"}
    assert shown("rania") == {"plain", "cash", "case", "words"} == reads("rania")
    assert reads("yusuf") == reads("layla") == reads("yousef") == set()
    # Somebody else's figure that rests on a case: the thread asks Evidence, this may not, so it says no.
    rooms.post("hana", f"/rooms/{room['id']}/members", {"person": "omar"})
    monkeypatch.setattr(thread, "case_for", lambda actor, case: {"id": case})
    assert shown("omar") - reads("omar") == {"case"} and "words" in reads("omar")

    ran = []
    hana = actor_for_person("hana")

    def note(*said):
        ran.append(said[2])
    event.listen(engine(), "before_cursor_execute", note)
    counts = []
    for ask in (asked[:1], asked, asked * 50):
        ran.clear()
        service.may_read(hana, ask)
        counts.append(sum("di.rooms_" in q for q in ran))
    event.remove(engine(), "before_cursor_execute", note)
    assert counts == [2, 2, 2] and not any("FOR UPDATE" in q for q in ran)

    rooms.post("hana", f"{at}/{waiting['id']}/evidence", {"evidence": [FIGURE]})
    assert "waiting" in reads("rania") and "waiting" in shown("rania")
    rooms.ask("hana", "DELETE", f"{at}/{waiting['id']}", expect=200)
    assert "waiting" not in reads("rania") | reads("hana") | shown("rania")
    rooms.ask("hana", "DELETE", f"/rooms/{room['id']}/members/rania", expect=200)
    assert reads("rania") == set() and "plain" in reads("hana")
