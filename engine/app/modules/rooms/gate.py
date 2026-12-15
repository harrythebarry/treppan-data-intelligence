"""Who may read a room, and what in it. Every path goes through here: the routes, the live feed, search, Home, watches,
notices and other modules.

- A room stands on one KPI in one definite place. A person may open it when they are a member now, hold the `rooms` part,
  and their own View on that KPI covers every row of the place. Tracked opens no room.
- What is in a room can rest on more than the room's figure (a card, a posted figure, a checked claim). Each such thing
  records its `reads` (domain -> the rows), and a member who does not cover them is not given it.

Membership never opens a figure, and an access that narrows closes the room on the next call.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping

from sqlalchemy import text

from app.brain import BrainError, BrainUnavailable
from app.modules.figures import service as figures
from app.modules.figures.domains import domains_of_measures, domains_of_views, rows_open
from app.platform.actor import (
    DOMAINS,
    Actor,
    Scope,
    covers,
    grants_setting,
    no_access,
    scope_from_setting,
    union,
)
from app.platform.errors import DataError
from app.platform.people import actor_for_person

CLOSED = ("closed", "archived")
NOT_IN = "You are not in this room. Ask its owner to invite you."
NARROWED = "Your data access no longer covers this room."


# -- places -----------------------------------------------------------------------------------------
def settle(actor: Actor, kpi: str, slice_: str, pub=None) -> tuple[str, Scope]:
    """(the place's name, the rows it is). "Group" for somebody who sees one company or one project is that one, by its
    name; for somebody who sees several, it is no one place, so they choose."""
    pub = pub or figures.active_load()
    if kpi not in figures._model(pub).measures:
        raise DataError("not_found", "That figure is not in the catalogue.")
    name, _, place = figures.locate(pub, slice_)
    rows = rows_open(actor, domains_of_measures([kpi]))
    if place is None and rows != "*":
        if not rows:
            raise DataError("out_of_scope", "This figure is outside your access.")
        only = rows[0] if len(rows) == 1 else None
        if only is None or (only.projects is not None and len(only.projects) > 1):
            raise DataError("invalid", "Choose a company or a project: your access to this figure covers several.")
        name, _, place = figures.locate(pub, only.projects[0] if only.projects else only.business)
    wanted: Scope = "*" if place is None else (place,)
    if not covers(rows, wanted):
        raise DataError("out_of_scope", "This figure is outside your access.")
    return name, wanted


# -- what a thing rests on ----------------------------------------------------------------------------
Reads = Mapping[str, str]


def reads_of(kpi: str, rows: Scope, views: Iterable[str] = ()) -> dict[str, str]:
    """What a figure rests on: its domain (and, for rows of a view, the view's domains) over a place."""
    return {d: grants_setting(rows) for d in (*domains_of_measures([kpi]), *domains_of_views(views))}


def merge(*many: Reads | None) -> dict[str, str]:
    out: dict[str, Scope] = {}
    for reads in many:
        for domain, rows in (reads or {}).items():
            out[domain] = union(out.get(domain, ()), scope_from_setting(rows))
    return {d: grants_setting(rows) for d, rows in sorted(out.items())}


def covered(actor: Actor, reads: Reads | None) -> bool:
    """Whether a person may have what rests on these reads. A domain that is no longer one is closed to everybody."""
    return all(domain in DOMAINS and covers(rows_open(actor, (domain,)), scope_from_setting(rows))
               for domain, rows in (reads or {}).items())


# -- the room ----------------------------------------------------------------------------------------
def opens(actor: Actor, room: Mapping) -> bool:
    """Whether a person's access covers the room's place, member or not. A figure no longer in the catalogue opens to
    nobody."""
    if actor.kind != "person" or not actor.has("rooms"):
        return False
    try:
        return covers(rows_open(actor, domains_of_measures([room["kpi"]])), scope_from_setting(room["place"]))
    except DataError:
        return False


def refusal(conn, actor: Actor, room: Mapping | None) -> str | None:
    """Why this person may not read the room now: not_found, forbidden or out_of_scope; None when they may."""
    if room is None or room["deleted_at"] is not None:
        return "not_found"
    inside = conn.execute(text("SELECT 1 FROM di.rooms_members WHERE room_id=:r AND person=:p AND removed_at IS NULL"),
                          {"r": room["id"], "p": actor.id}).first()
    if inside is None:
        return "forbidden"
    return None if opens(actor, room) else "out_of_scope"


def row(conn, room_id: str, lock: bool = False) -> dict | None:
    found = conn.execute(text("SELECT * FROM di.rooms_rooms WHERE id=:id" + (" FOR UPDATE" if lock else "")),
                         {"id": room_id}).mappings().first()
    return dict(found) if found else None


def room(conn, actor: Actor, room_id: str, *, lock: bool = False, change: bool = False, own: str | None = None) -> dict:
    """The room, for somebody who may read it. `lock` before a write; `change` refuses a closed room; `own` refuses
    anybody but its owner, saying what they may not do."""
    found = row(conn, room_id, lock)
    why = refusal(conn, actor, found)
    if why:
        raise DataError(why, {"not_found": "No such room.", "forbidden": NOT_IN, "out_of_scope": NARROWED}[why])
    if own and found["owner"] != actor.id:
        raise DataError("not_owner", f"Only the room’s owner can {own}.")
    if change and found["state"] in CLOSED:
        raise DataError("is_record", "The room is closed: it is kept as it is.")
    return found


def touch(conn, room_id: str, *, version: bool = False, **values) -> None:
    """Something in the room changed. `seq` moves the live feed; `version` is for what two people can collide on."""
    sets = ["seq=seq+1"] + (["version=version+1", "updated_at=now()"] if version else [])
    sets += [f"{column}=:{column}" for column in values]
    conn.execute(text(f"UPDATE di.rooms_rooms SET {', '.join(sets)} WHERE id=:id"), {"id": room_id, **values})


# -- people --------------------------------------------------------------------------------------------
def person(person_id: str) -> Actor:
    """Somebody with their access as it is now, asked of Brain. Refused when Brain is away or does not know them."""
    try:
        found = actor_for_person(person_id)
    except (BrainError, BrainUnavailable) as error:
        raise DataError("data_unavailable", "Brain did not answer, so their access could not be checked. Try again in a "
                                            "moment.") from error
    if found.kind != "person" or (not found.positions and found.name == no_access(person_id).name):
        raise DataError("invalid", "No such person.")
    return found


def same_version(room: Mapping, version: int) -> None:
    if room["version"] != version:
        raise DataError("version_conflict", "Someone changed the room first. Look again, then try once more.")
