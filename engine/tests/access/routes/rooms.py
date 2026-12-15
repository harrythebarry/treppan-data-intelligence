"""Datarooms: words, cards and decisions may state a figure. The person here is the room's owner and still a member, and
holds no level now: every path into the room is closed to them. The changes that need a version are refused the same way;
tests/rooms/test_access.py calls each of those with one."""

from __future__ import annotations

from sqlalchemy import text

from app.db import json_param

D = "/api/data/v1"
R = D + "/rooms/{room_id}"
M = R + "/messages/{message_id}"
VERSIONED = "asks for the version first; refused with one in tests/rooms/test_access.py"
CLOSED = {"refused": True}
FIGURE = [{"kind": "figure", "ref": "FREE_CASH"}]
ROUTES = {
    ("GET", D + "/rooms"): {},
    ("POST", D + "/rooms"): {"json": {"title": "Cash", "subject": {"kind": "blank"}, "kpi": "FREE_CASH"}, "refused": True},
    ("GET", D + "/rooms/filing-options"): "names of departments and projects, from Brain",
    ("GET", D + "/rooms/meeting-series"): "names of the person's own meeting series, from Brain",
    ("GET", R): CLOSED, ("PATCH", R): VERSIONED, ("DELETE", R): VERSIONED,
    ("POST", R + ":restore"): CLOSED, ("POST", R + ":read"): CLOSED,
    ("POST", R + ":handover"): VERSIONED, ("POST", R + ":close"): VERSIONED,
    ("POST", R + ":reopen"): VERSIONED, ("POST", R + ":archive"): VERSIONED,
    ("POST", R + "/members"): {"json": {"person": "rania"}, "refused": True},
    ("DELETE", R + "/members/{person}"): {"path": {"person": "rania"}, "refused": True},
    ("POST", R + "/members/{person}:restore"): {"path": {"person": "rania"}, "refused": True},
    ("GET", R + "/messages"): CLOSED,
    ("POST", R + "/messages"): {"json": {"text": "Hello"}, "refused": True},
    ("PATCH", M): {"json": {"text": "Hello"}, "refused": True},
    ("DELETE", M): CLOSED, ("POST", M + ":restore"): CLOSED,
    ("POST", M + "/evidence"): {"json": {"evidence": FIGURE}, "refused": True},
    ("POST", M + ":check"): "needs the language model first; refused in tests/rooms/test_access.py",
    ("POST", R + "/decision"): {"json": {"text": "Hold", "evidence": FIGURE}, "refused": True},
    ("POST", R + "/decision:agree"): CLOSED,
    ("POST", R + "/decision:disagree"): {"json": {"reason": "No"}, "refused": True},
    ("POST", R + "/decision:withdraw"): CLOSED, ("POST", R + "/decision:restore"): CLOSED,
    ("GET", R + "/tasks"): CLOSED, ("GET", R + "/events"): CLOSED, ("GET", R + "/pre-read"): CLOSED,
    ("PUT", R + "/meeting"): VERSIONED, ("DELETE", R + "/meeting"): VERSIONED,
}
# The engine's own rooms and messages have ids of another kind, so each path names ours.
MINE = {"room_id": "room-mine", "message_id": "msg-mine"}
for (_, path), how in ROUTES.items():
    if isinstance(how, dict) and "{room_id}" in path:
        ROUTES[(_, path)] = {**how, "path": {**MINE, **how.get("path", {})}}
SHOWS = [("GET", D + "/rooms"), ("GET", R), ("GET", R + "/messages"), ("GET", R + "/pre-read")]


def store(conn, owner, planted, publication_id) -> dict:
    """A room of theirs on free cash, with the figure in everything that takes words, and in a card."""
    def put(sql, **values):
        conn.execute(text(sql), {"me": owner, "p": publication_id, "words": f"Free cash is {planted}", **values})

    put("""INSERT INTO di.rooms_rooms(id,title,subject_kind,subject_ref,kpi,slice,place,owner,state,created_by)
           VALUES('room-mine','Cash','figure','FREE_CASH','FREE_CASH','Group','*',:me,'decision_proposed',:me)""")
    put("INSERT INTO di.rooms_about VALUES('room-mine',:words)")
    put("INSERT INTO di.rooms_members(room_id,person,position,added_by) VALUES('room-mine',:me,1,:me),('room-mine','rania',2,:me)")
    evidence = json_param([{"kind": "figure", "ref": "FREE_CASH", "label": f"Free cash {planted}", "slice": "Group",
                            "reads": {"cash": "*"}}])
    card = json_param({"card": {"route": "certified", "title": "Free cash", "value": planted, "note": ""},
                       "reads": {"cash": "*"}, "answer": "ans-x"})
    put("""INSERT INTO di.rooms_messages(id,room_id,author,text,card,evidence,shown_at)
           VALUES('msg-mine','room-mine',:me,:words,CAST(:c AS jsonb),CAST(:e AS jsonb),now())""", c=card, e=evidence)
    put("""INSERT INTO di.rooms_decisions(id,room_id,text,proposer,evidence,reads)
           VALUES('dec-mine','room-mine',:words,'rania',CAST(:e AS jsonb),'{"cash":"*"}')""", e=evidence)
    put("INSERT INTO di.rooms_answers VALUES('dec-mine','rania',false,:words)")
    put("""INSERT INTO di.rooms_prereads(room_id,meets_at,publication_id,last_n,decision_id)
           SELECT 'room-mine', now(), :p, max(n), 'dec-mine' FROM di.rooms_messages WHERE room_id='room-mine'""")
    return {}
