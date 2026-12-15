"""Datarooms: rooms and their members, and what the rest of the app asks of them (harness/memory/rooms-api.md).

A room is opened on a figure in one place (gate.py says who may read it), moves from opened through discussing and a
proposed decision to closed, and ends in an outcome. Closed rooms and recorded decisions are kept as they are.
The thread is in thread.py, decisions in decisions.py, the live feed in feed.py.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from datetime import datetime, timedelta, timezone

from sqlalchemy import text

from app.db import all_rows, engine
from app.modules.access import service as access
from app.modules.boards import places
from app.modules.figures import service as figures
from app.modules.home import service as home
from app.modules.lens import attention, signals, watches
from app.modules.lens.words import plain
from app.modules.tasks import service as tasks
from app.platform import audit, lifecycle, schedule
from app.platform.actor import Actor, grants_setting
from app.platform.errors import DataError
from app.platform.outbox import has_figure

from . import checks, decisions, gate, notices, series, thread
from .settings import REOPEN_DAYS

RECORD = """state IN ('closed','archived') OR EXISTS (SELECT 1 FROM di.rooms_decisions d WHERE d.room_id=di.rooms_rooms.id
            AND d.recorded_at IS NOT NULL)"""


# -- reading -----------------------------------------------------------------------------------------
def members_of(room_ids: Iterable[str], conn=None) -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = {}
    for m in all_rows("""SELECT * FROM di.rooms_members WHERE room_id = ANY(:ids) AND removed_at IS NULL
                         ORDER BY position, joined_at""", {"ids": list(room_ids)}, conn):
        out.setdefault(m["room_id"], []).append(dict(m))
    return out


def unread_of(actor: Actor, room_ids: Iterable[str], conn=None) -> dict[str, int]:
    """Others' messages shown to this person since they last opened each room. A held or deleted one does not count."""
    return {r["room_id"]: r["n"] for r in all_rows(
        """SELECT x.room_id, count(*) AS n FROM di.rooms_messages x
           JOIN di.rooms_members m ON m.room_id=x.room_id AND m.person=:me AND m.removed_at IS NULL
           WHERE x.room_id = ANY(:ids) AND x.author<>:me AND NOT x.held AND x.deleted_at IS NULL AND x.shown_at > m.read_at
           GROUP BY x.room_id""", {"me": actor.id, "ids": list(room_ids)}, conn)}


def head(room: Mapping) -> dict:
    """What may be said of a room to somebody whose access covers it: nothing of its discussion."""
    from app.modules.figures.domains import domain_of

    out = {"id": room["id"], "title": room["title"], "subject": {"kind": room["subject_kind"], "ref": room["subject_ref"]},
           "kpi": room["kpi"], "slice": room["slice"], "scope": [{"domain": domain_of(room["kpi"]), "ref": room["slice"]}],
           "owner": room["owner"], "state": room["state"], "members": [], "tasks": [], "unread": 0,
           **lifecycle.lifecycle_of(room)}
    if room["outcome"]:
        out["outcome"] = room["outcome"]
    if room["filed_kind"]:
        out["filedUnder"] = {"kind": room["filed_kind"], "ref": room["filed_ref"]}
    if room["closed_at"]:
        out["closedAt"] = room["closed_at"]
    return out


def present_all(actor: Actor, rooms: list[Mapping], conn=None) -> list[dict]:
    """Rooms as a member reads them. The caller has been through the gate for each."""
    ids = [r["id"] for r in rooms]
    members, unread, every, tasks = (members_of(ids, conn), unread_of(actor, ids, conn), decisions.of_rooms(ids, conn),
                                     decisions.raised(ids, conn))
    about = {r["room_id"]: r["words"] for r in all_rows("SELECT * FROM di.rooms_about WHERE room_id = ANY(:ids)",
                                                        {"ids": ids}, conn)}
    cut = {r["room_id"]: r["at"] for r in all_rows("""SELECT room_id, max(meets_at) AS at FROM di.rooms_prereads
                         WHERE room_id = ANY(:ids) GROUP BY room_id""", {"ids": ids}, conn)}
    out = []
    for r in rooms:
        live, earlier = decisions.split(every.get(r["id"], []))
        shown = head(r) | {
            "members": [{"person": m["person"], "role": m["role"]} for m in members.get(r["id"], [])],
            "tasks": [t["task_id"] for t in tasks.get(r["id"], [])], "unread": unread.get(r["id"], 0)}
        if r["id"] in about:
            shown["description"] = about[r["id"]]
        if live:
            shown["decision"] = decisions.show(actor, live)
        if earlier:
            shown["recorded"] = [decisions.show(actor, d) for d in earlier]
        if r["series_id"]:
            shown["meeting"] = {"series": r["series_id"], "name": r["series_name"], "meetsAt": r["meets_at"],
                                "everyDays": r["repeat_days"]}
        if r["id"] in cut:
            shown["preReadFor"] = cut[r["id"]]
        out.append(shown)
    return out


def present(conn, actor: Actor, room_id: str) -> dict:
    return one_room(conn, actor, gate.row(conn, room_id))


def get(conn, actor: Actor, room_id: str) -> dict:
    return one_room(conn, actor, gate.room(conn, actor, room_id))


def mine(actor: Actor, conn=None) -> list[dict]:
    """The rooms this person is in and may open now, the latest change first."""
    return [dict(r) for r in all_rows("""SELECT r.* FROM di.rooms_rooms r JOIN di.rooms_members m ON m.room_id=r.id
        WHERE m.person=:me AND m.removed_at IS NULL AND r.deleted_at IS NULL ORDER BY r.updated_at DESC, r.id""",
                                      {"me": actor.id}, conn) if gate.opens(actor, r)]


def in_departments(actor: Actor) -> set[str]:
    """The names of the departments this person holds a position in or over."""
    org = places.org()
    if any(p.at == "group" for p in actor.positions):
        return {places.name_of("department", d.id) for d in org.departments}
    ids = {ref for scope, ref in places.places_of(actor.positions) if scope == "department"}
    over = {p.ref for p in actor.positions if p.at == "company"}
    return {places.name_of("department", d.id) for d in org.departments if d.id in ids or d.company_id in over}


def listed(actor: Actor, view: str | None) -> list[dict]:
    with engine().connect() as conn:
        rooms = mine(actor, conn)
        if view != "department":
            if view:
                rooms = [r for r in rooms if (r["state"] in gate.CLOSED) == (view == "closed")]
            return present_all(actor, rooms, conn)
        names, inside = in_departments(actor), {r["id"] for r in rooms}
        filed = [dict(r) for r in all_rows("""SELECT * FROM di.rooms_rooms WHERE deleted_at IS NULL AND
                     filed_kind='department' AND filed_ref = ANY(:names) ORDER BY updated_at DESC, id""",
                                           {"names": list(names)}, conn) if gate.opens(actor, r)]
        full = {r["id"]: r for r in present_all(actor, [r for r in filed if r["id"] in inside], conn)}
        members = members_of([r["id"] for r in filed], conn)
        return [full.get(r["id"]) or head(r) | {"memberCount": len(members.get(r["id"], []))} for r in filed]


def filing_options() -> dict:
    org = places.org()
    if not org.companies and not org.departments:
        raise DataError("data_unavailable", "Brain did not answer, so departments and projects cannot be listed. Try again "
                                            "in a moment.")
    return {"departments": sorted({places.name_of("department", d.id) for d in org.departments}),
            "projects": sorted({p.name for p in org.projects if not p.archived})}


def check_filing(filed) -> None:
    if filed.ref not in filing_options()[f"{filed.kind}s"]:
        raise DataError("invalid", f"No such {filed.kind} in Brain.")


# -- rooms ----------------------------------------------------------------------------------------------
def check_title(title: str) -> None:
    """A title leaves the app in notices, so it names people and directions. A KPI's own name may hold a number."""
    if not title:
        raise DataError("invalid", "Say what the room is about.")
    words = title.casefold()
    labels = (m["label"] for m in figures._model(figures.active_load()).measures.values())
    for label in sorted(labels, key=len, reverse=True):
        words = words.replace(label.casefold(), " ")
    if has_figure(words):
        raise DataError("figure_in_title", "The title carries a figure. Use names and directions only.")


def subject_of(conn, actor: Actor, subject, kpi: str, name: str) -> tuple[str, str]:
    """What the room was opened from, checked: a signal or a case must be one its opener can open, on this figure."""
    if subject.kind == "signal":
        signal = signals.fetch(conn, actor, subject.ref)
        if signal["kpi"] != kpi or figures.fold(signal["slice"]) != figures.fold(name):
            raise DataError("invalid", "That signal is about another figure.")
    elif subject.kind == "case" and thread.case_for(actor, subject.ref) is None:
        raise DataError("not_found", "No such case, or it is outside your access.")
    elif subject.kind in ("figure", "blank"):
        return subject.kind, kpi
    return subject.kind, subject.ref


def describe(conn, room_id: str, words: str | None) -> None:
    conn.execute(text("DELETE FROM di.rooms_about WHERE room_id=:r"), {"r": room_id})
    if words:
        conn.execute(text("INSERT INTO di.rooms_about(room_id,words) VALUES(:r,:w)"), {"r": room_id, "w": words})


def create(conn, actor: Actor, body) -> dict:
    check_title(body.title)
    name, rows = gate.settle(actor, body.kpi, body.slice)
    figures.figure(actor, body.kpi, name)           # a figure that cannot be cut to the place opens no room
    kind, ref = subject_of(conn, actor, body.subject, body.kpi, name)
    room_id = conn.execute(text("""INSERT INTO di.rooms_rooms(title,subject_kind,subject_ref,kpi,slice,place,owner,created_by)
                                     VALUES(:t,:sk,:sr,:k,:s,:p,:o,:o) RETURNING id"""),
                           {"t": body.title, "sk": kind, "sr": ref, "k": body.kpi, "s": name,
                            "p": grants_setting(rows), "o": actor.id}).scalar_one()
    conn.execute(text("""INSERT INTO di.rooms_members(room_id,person,role,position,added_by)
                         VALUES(:r,:p,:role,1,:p)"""),
                 {"r": room_id, "p": actor.id, "role": f"{actor.title} · opened the room" if actor.title else "Opened the room"})
    describe(conn, room_id, body.description)
    audit.record(conn, "room.opened", "room", room_id, after={"title": body.title, "kpi": body.kpi, "slice": name,
                                                              "subject": kind})
    return present(conn, actor, room_id)


def update(conn, actor: Actor, room_id: str, body, version: int) -> dict:
    room = gate.room(conn, actor, room_id, lock=True, change=True, own="change its settings")
    gate.same_version(room, version)
    given, values = body.model_fields_set, {}
    if "title" in given:
        check_title(body.title or "")
        values["title"] = body.title
    if "description" in given:
        describe(conn, room_id, body.description)
    if "filedUnder" in given:
        if body.filedUnder:
            check_filing(body.filedUnder)
        values |= {"filed_kind": body.filedUnder and body.filedUnder.kind, "filed_ref": body.filedUnder and body.filedUnder.ref}
    gate.touch(conn, room_id, version=True, **values)
    audit.record(conn, "room.updated", "room", room_id, before={k: room[k] for k in values},
                 after=values | {"changed": sorted(given)})
    return present(conn, actor, room_id)


def remove(conn, actor: Actor, room_id: str, version: int) -> dict:
    room = gate.room(conn, actor, room_id, lock=True, own="delete it")
    gate.same_version(room, version)
    decision = decisions.current(conn, room_id)
    if room["state"] not in gate.CLOSED and decision and not decision["withdrawn_at"] and not decision["recorded_at"]:
        raise DataError("has_decision", "A decision is proposed. Withdraw it before the room is deleted.")
    out = lifecycle.soft_delete(conn, "room", room_id, version)
    gate.touch(conn, room_id)
    return out


def restore(conn, actor: Actor, room_id: str) -> dict:
    room = gate.row(conn, room_id, lock=True)
    if room is None or room["deleted_at"] is None or room["owner"] != actor.id:
        raise DataError("not_found", "No such deleted room.")
    if not gate.opens(actor, room):
        raise DataError("out_of_scope", gate.NARROWED)
    lifecycle.restore(conn, "room", room_id)
    gate.touch(conn, room_id)
    return present(conn, actor, room_id)


def mark_read(conn, actor: Actor, room_id: str) -> dict:
    gate.room(conn, actor, room_id)
    conn.execute(text("UPDATE di.rooms_members SET read_at=now() WHERE room_id=:r AND person=:p"),
                 {"r": room_id, "p": actor.id})
    notices.read(conn, actor.id, room_id)
    return {"id": room_id, "unread": 0}


# -- members ----------------------------------------------------------------------------------------------
def name_of(person_id: str, found: Actor | None = None) -> str:
    return (found and found.name) or next((p["name"] for p in access.known_people() if p["id"] == person_id), "") or "They"


def fits(person_id: str, room: Mapping) -> Actor:
    """The person as a member of this room, or a refusal that says their access does not cover it and nothing more."""
    found = gate.person(person_id)
    if not gate.opens(found, room):
        raise DataError("out_of_scope", f"{name_of(person_id, found)} can’t join: their access does not cover this room’s data.")
    return found


def add_member(conn, actor: Actor, room_id: str, person_id: str) -> dict:
    room = gate.room(conn, actor, room_id, lock=True, change=True)
    found = fits(person_id, room)
    held = conn.execute(text("SELECT * FROM di.rooms_members WHERE room_id=:r AND person=:p"),
                        {"r": room_id, "p": person_id}).mappings().first()
    if held and held["removed_at"] is None:
        raise DataError("invalid", f"{name_of(person_id, found)} is already a member.")
    roles, _ = access.read_state()
    role = found.title or next((roles[p.role].name for p in found.positions if p.role in roles), "")
    conn.execute(text("""INSERT INTO di.rooms_members(room_id,person,role,position,added_by)
                         SELECT :r,:p,:role,COALESCE(max(position),0)+1,:by FROM di.rooms_members WHERE room_id=:r
                         ON CONFLICT (room_id,person) DO UPDATE SET role=:role, added_by=:by, joined_at=now(), read_at=now(),
                           digested_at=NULL, removed_at=NULL, removed_by=NULL, position=EXCLUDED.position"""),
                 {"r": room_id, "p": person_id, "role": role, "by": actor.id})
    gate.touch(conn, room_id, version=True)
    notices.add(conn, room_id, "invited", f"{room_id}-{room['version']}", to=[person_id])
    audit.record(conn, "room.member_added", "room", room_id, after={"person": person_id})
    return present(conn, actor, room_id)


def remove_member(conn, actor: Actor, room_id: str, person_id: str) -> dict:
    """The owner takes somebody out, or a member leaves."""
    leaving = person_id == actor.id
    room = gate.room(conn, actor, room_id, lock=True, change=True, own=None if leaving else "remove a member")
    if person_id == room["owner"]:
        raise DataError("invalid", "The owner stays in the room. Hand it over first.")
    gone = conn.execute(text("""UPDATE di.rooms_members SET removed_at=now(), removed_by=:by WHERE room_id=:r AND person=:p
                                AND removed_at IS NULL"""), {"r": room_id, "p": person_id, "by": actor.id}).rowcount
    if not gone:
        raise DataError("not_found", "They are not a member.")
    gate.touch(conn, room_id, version=True)
    audit.record(conn, "room.member_removed", "room", room_id, after={"person": person_id})
    return present(conn, actor, room_id)


def restore_member(conn, actor: Actor, room_id: str, person_id: str) -> dict:
    """Undo a removal: they come back to their place, if their access still covers the room."""
    room = gate.room(conn, actor, room_id, lock=True, change=True, own="put a member back")
    held = conn.execute(text("SELECT * FROM di.rooms_members WHERE room_id=:r AND person=:p"),
                        {"r": room_id, "p": person_id}).mappings().first()
    if held is None:
        raise DataError("not_found", "They were never a member.")
    if held["removed_at"] is None:
        raise DataError("invalid", "They are already a member.")
    fits(person_id, room)
    conn.execute(text("UPDATE di.rooms_members SET removed_at=NULL, removed_by=NULL WHERE room_id=:r AND person=:p"),
                 {"r": room_id, "p": person_id})
    gate.touch(conn, room_id, version=True)
    audit.record(conn, "room.member_restored", "room", room_id, after={"person": person_id})
    return present(conn, actor, room_id)


def owner_lost(conn, room: Mapping) -> bool:
    """Whether the owner can no longer open their own room, or is no longer in Brain. Not known while Brain is away:
    that is refused, and nobody else may act."""
    inside = conn.execute(text("SELECT 1 FROM di.rooms_members WHERE room_id=:r AND person=:p AND removed_at IS NULL"),
                          {"r": room["id"], "p": room["owner"]}).first()
    if inside is None:
        return True
    try:
        return not gate.opens(gate.person(room["owner"]), room)
    except DataError as error:
        if error.code == "invalid":       # Brain answered, and knows nobody by that id
            return True
        raise


def one_room(conn, actor: Actor, room: Mapping) -> dict:
    """One room, saying when its owner is away from it, so that another member may hand it on."""
    shown = present_all(actor, [room], conn)[0]
    if room["owner"] != actor.id:
        try:
            if owner_lost(conn, room):
                shown["ownerAway"] = True
        except DataError:                 # not known now: the room still opens
            pass
    return shown


def handover(conn, actor: Actor, room_id: str, to: str, version: int) -> dict:
    room = gate.room(conn, actor, room_id, lock=True)
    # A room whose owner can no longer open it would stay without one: any member may then hand it on.
    if room["owner"] != actor.id and not owner_lost(conn, room):
        raise DataError("not_owner", "Only the room’s owner can hand it over.")
    gate.same_version(room, version)
    if to == room["owner"]:
        raise DataError("invalid", "They already own the room.")
    if to not in {m["person"] for m in members_of([room_id], conn).get(room_id, [])}:
        raise DataError("invalid", "Only a member can own the room.")
    if not gate.opens(gate.person(to), room):
        raise DataError("out_of_scope", f"{name_of(to)} can’t own it: their access no longer covers this room’s data.")
    gate.touch(conn, room_id, version=True, owner=to)
    audit.record(conn, "room.handed_over", "room", room_id, before={"owner": room["owner"]}, after={"owner": to})
    return present(conn, actor, room_id)


# -- closing ----------------------------------------------------------------------------------------------
def close(conn, actor: Actor, room_id: str, body, version: int) -> dict:
    room = gate.room(conn, actor, room_id, lock=True, change=True, own="close it")
    gate.same_version(room, version)
    if body.filedUnder:
        check_filing(body.filedUnder)
    if body.outcome == "decision":
        decisions.record(conn, actor, room_id)
    elif body.outcome == "tasks" and not decisions.raised([room_id], conn):
        raise DataError("invalid", "Raise a task from the room first.")
    filed = {"filed_kind": body.filedUnder.kind, "filed_ref": body.filedUnder.ref} if body.filedUnder else {}
    gate.touch(conn, room_id, version=True, state="closed", outcome=body.outcome, closed_by=actor.id,
               closed_at=datetime.now(timezone.utc), series_id=None, series_name=None, meets_at=None, repeat_days=None, **filed)
    notices.add(conn, room_id, "closed", f"{room_id}-{version}", but=actor.id)
    audit.record(conn, "room.closed", "room", room_id, after={"outcome": body.outcome, **filed})
    return present(conn, actor, room_id)


def reopen(conn, actor: Actor, room_id: str, version: int) -> dict:
    room = gate.room(conn, actor, room_id, lock=True, own="reopen it")
    gate.same_version(room, version)
    if room["state"] == "archived":
        raise DataError("is_record", "An archived room is kept as the record.")
    if room["state"] != "closed":
        raise DataError("invalid", "The room is open.")
    if room["closed_at"] < datetime.now(timezone.utc) - timedelta(days=REOPEN_DAYS):
        raise DataError("is_record", "A room can be reopened within 30 days of closing.")
    d = decisions.current(conn, room_id)
    state = ("decision_proposed" if d and not d["withdrawn_at"] and not d["recorded_at"] else
             "discussing" if d and d["recorded_at"] else decisions.state_without(conn, room_id))
    gate.touch(conn, room_id, version=True, state=state, outcome=None, closed_at=None, closed_by=None)
    notices.add(conn, room_id, "reopened", f"{room_id}-{version}", but=actor.id)
    audit.record(conn, "room.reopened", "room", room_id)
    return present(conn, actor, room_id)


def archive(conn, actor: Actor, room_id: str, version: int) -> dict:
    room = gate.room(conn, actor, room_id, lock=True, own="archive it")
    gate.same_version(room, version)
    if room["state"] != "closed":
        raise DataError("invalid", "Close the room before archiving it.")
    gate.touch(conn, room_id, version=True, state="archived")
    audit.record(conn, "room.archived", "room", room_id)
    return present(conn, actor, room_id)


def tasks_of(conn, actor: Actor, room_id: str) -> list[dict]:
    gate.room(conn, actor, room_id)
    return decisions.show_raised(decisions.raised([room_id], conn).get(room_id, []))


# -- what the rest of the app asks (harness/memory/rooms-api.md) ------------------------------------------------
def ask_context(actor: Actor, room_id: str) -> dict:
    """What a private question in a room is about."""
    with engine().connect() as conn:
        room = gate.room(conn, actor, room_id)
    return {"id": room["id"], "title": room["title"], "kpi": room["kpi"], "slice": room["slice"]}


def search(actor: Actor, words: str, limit: int = 10) -> list[dict]:
    wanted = figures.fold(words)
    found = [r for r in mine(actor) if wanted and wanted in figures.fold(r["title"])]
    return [{"id": r["id"], "title": r["title"], "state": r["state"]} for r in found[:limit]]


def open_rooms_on(actor: Actor, kpi: str, slice_: str | None = None) -> list[dict]:
    return [{"id": r["id"], "title": r["title"]} for r in mine(actor) if r["kpi"] == kpi and r["state"] not in gate.CLOSED
            and (slice_ is None or figures.fold(r["slice"]) == figures.fold(slice_))]


def statement(actor: Actor, room_id: str, message_id: str) -> dict:
    """A message's words for Evidence to check as a claim: to its author only. A plain read: Evidence asks for it while
    its own transaction holds the room (`link_case`, which is what refuses a closed room), so it must wait for no lock."""
    with engine().connect() as conn:
        room, m = thread.own(conn, actor, room_id, message_id, "check the claim of a message", read=True)
    if not m["text"]:
        raise DataError("invalid", "Only a written statement can be checked.")
    here = gate.reads_of(room["kpi"], gate.scope_from_setting(room["place"]))
    return {"room": room_id, "title": room["title"], "message": message_id, "text": m["text"], "kpi": room["kpi"],
            "slice": room["slice"], "reads": gate.merge(here, thread.rests_on(m))}


def may_open(actor: Actor, room_ids: Iterable[str]) -> set[str]:
    """Which of these rooms this person may open now: a live member whose access covers the room. One query for them all,
    and nothing about the others: a room that is not there and one they may not open are both simply left out."""
    ids = {i for i in room_ids if i}
    return {r["id"] for r in all_rows("""SELECT r.* FROM di.rooms_rooms r JOIN di.rooms_members m ON m.room_id=r.id
        WHERE r.id = ANY(:ids) AND m.person=:me AND m.removed_at IS NULL AND r.deleted_at IS NULL""",
                                      {"ids": list(ids), "me": actor.id}) if gate.opens(actor, r)} if ids else set()


def may_read(actor: Actor, pairs: Iterable[tuple[str, str]]) -> set[tuple[str, str]]:
    """Which of these (room, message) pairs this person would get the words of now, as `thread.show` decides it. Two
    queries for them all, no lock, and Evidence is not asked (it asks here): where only a case could say whether a figure
    is open to them, the answer is no. Missing, deleted, held and closed are all simply left out."""
    pairs = {(r, m) for r, m in pairs if r and m}
    rooms = may_open(actor, {r for r, _ in pairs})
    ids = [m for r, m in pairs if r in rooms]
    if not ids:
        return set()
    return {(m["room_id"], m["id"]) for m in all_rows("SELECT * FROM di.rooms_messages WHERE id = ANY(:ids)", {"ids": ids})
            if (m["room_id"], m["id"]) in pairs and m["room_id"] in rooms
            and thread.has_words_for(actor, m, any(e["kind"] == "case" for e in m["evidence"]))}


def link_case(conn, actor: Actor, room_id: str, message_id: str, case_id: str) -> None:
    """The message shows its Evidence case, to whoever may open it. The case releases nothing: a verdict or evidence does."""
    thread.own(conn, actor, room_id, message_id, "check the claim of a message")
    conn.execute(text("UPDATE di.rooms_messages SET claim=:c WHERE id=:m"), {"c": case_id, "m": message_id})
    gate.touch(conn, room_id)


def decision_record(actor: Actor, room_id: str) -> dict:
    """A room's outcome for an evidence pack, cut to this person: the decision now, those recorded before, its tasks.

    `decision["reads"]` is what its evidence was computed from, or None when that is not wholly known. It is for other
    modules on the server only: it names domains and businesses this person may not hold, so it never goes in an answer."""
    with engine().connect() as conn:
        shown = get(conn, actor, room_id)
        if shown.get("decision"):
            live, _ = decisions.split(decisions.of_rooms([room_id], conn)[room_id])
            shown["decision"] = {**shown["decision"], "reads": decisions.rests_on(live)}
        return {"room": room_id, "title": shown["title"], "state": shown["state"], "outcome": shown.get("outcome"),
                "decision": shown.get("decision"), "recorded": shown.get("recorded", []),
                "tasks": tasks_of(conn, actor, room_id)}


# -- Home, figures, watches ----------------------------------------------------------------------------------
def around(actor: Actor, kpi: str, slice_: str) -> tuple[list[dict], int]:
    """The open rooms on a figure. Rooms this person is not in are counted, when their access covers them; a room they
    could not be invited to is not mentioned."""
    inside = open_rooms_on(actor, kpi, slice_)
    others = [r for r in all_rows("SELECT * FROM di.rooms_rooms WHERE kpi=:k AND deleted_at IS NULL AND closed_at IS NULL",
                                  {"k": kpi}) if figures.fold(r["slice"]) == figures.fold(slice_) and gate.opens(actor, r)]
    return [{"kind": "room", **r} for r in inside], len(others) - len(inside)


def home_card(actor: Actor) -> dict:
    rooms = [r for r in mine(actor) if r["state"] not in gate.CLOSED]
    if not rooms:
        return {"count": 0, "label": "open rooms", "headline": "No open rooms"}
    unread = unread_of(actor, [r["id"] for r in rooms])
    fresh = next((r for r in rooms if unread.get(r["id"])), None)
    words = f"New messages in {plain(fresh['title'])}" if fresh else plain(rooms[0]["title"])
    return {"count": len(rooms), "label": "open room" if len(rooms) == 1 else "open rooms", "headline": words}


def home_needs(actor: Actor) -> list[dict]:
    """Decisions waiting for this person to agree or disagree."""
    rooms = {r["id"]: r for r in mine(actor) if r["state"] == "decision_proposed"}
    out = []
    for room_id, every in decisions.of_rooms(rooms).items():
        live, _ = decisions.split(every)
        if live and not live["recorded_at"] and actor.id != live["proposer"] and actor.id not in {
                a["person"] for a in live["answers"]}:
            out.append({"id": f"room-{room_id}", "module": "rooms", "title": plain(rooms[room_id]["title"]),
                        "detail": "A decision is proposed: agree or disagree", "due": live["at"].date().isoformat(),
                        "urgent": False, "to": f"/data/rooms/{room_id}"})
    return out


def conversations(actor: Actor, kpi: str, slice_: str | None) -> list[dict]:
    """For a watch: a room is something new to say each time the discussion moves, held messages apart."""
    rooms = [r for r in mine(actor) if r["kpi"] == kpi and (slice_ is None or figures.fold(r["slice"]) == figures.fold(slice_))]
    last = {r["room_id"]: r["n"] for r in all_rows("""SELECT room_id, max(n) AS n FROM di.rooms_messages WHERE
        room_id = ANY(:ids) AND NOT held AND deleted_at IS NULL AND author<>:me GROUP BY room_id""",
                                                   {"ids": [r["id"] for r in rooms], "me": actor.id})}
    return [{"id": f"{r['id']}:{last.get(r['id'], 0)}:{r['state']}", "title": plain(r["title"]),
             "link": f"/data/rooms/{r['id']}"} for r in rooms]


lifecycle.register("room", "di.rooms_rooms", is_record=RECORD, name_column="title")
figures.register_around("rooms", around)
tasks.register_rooms(lambda actor, ids: may_open(actor, ids))
attention.register_still("room", lambda actor, told: [
    r for r in told if r["object_id"] in may_open(actor, {t["object_id"] for t in told})])
home.register_module("rooms", home_card)
home.register_needs("rooms", home_needs)
watches.register_source("rooms", conversations)
schedule.register("rooms.checks", checks.give_up)
schedule.register("rooms.live_figures", thread.freeze_expired)
schedule.register("rooms.pre_reads", series.cut_due)
schedule.register("rooms.decision_tasks", decisions.raise_waiting)
schedule.register("rooms.notices", notices.send)
schedule.register("rooms.clear_deleted", thread.clear_deleted, every=3600)
