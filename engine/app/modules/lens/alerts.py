"""A person's own alerts: tell me when this figure, here, passes this line. Checked on every load with the access the
owner has then; told once for each crossing, when two loads agree. Nobody is told of a figure their access does not cover.

"Tell me when" said in a meeting is an alert of the speaker's: Brain creates it as them (`POST /me/alerts` with
`source` naming the meeting line), and the same line asked twice answers the alert it already made."""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping

from sqlalchemy import text

from app.db import all_rows
from app.modules.access import service as access
from app.modules.figures import service as figures
from app.platform import audit, lifecycle
from app.platform.access import ensure_owner
from app.platform.actor import Actor, acting_as
from app.platform.errors import DataError
from app.platform.http import check_version

from . import attention
from .audience import Directory

lifecycle.register("alert", "di.lens_alerts", name_column="title")

ANY = "Any project"
COLUMNS = {"slice": "slice", "op": "op", "value": "value", "frequency": "frequency", "alsoTell": "also_tell",
           "channels": "channels", "status": "status"}
AFRESH = ("slice", "op", "value")      # a changed condition starts again


def place(slice_: str) -> str:
    """"Any project" on an alert is the group's figure."""
    return figures.GROUP if slice_ == ANY else slice_


def subject(widget: Mapping, slice_: str) -> str:
    """Where the figure is: a tile that is cut to a company stays cut to it when it is asked for as a whole."""
    asked = place(slice_)
    return asked if asked != figures.GROUP else (widget.get("request") or {}).get("slice") or figures.GROUP


def present(row: Mapping, actor: Actor) -> dict:
    """An alert as its owner sees it: without the value it waits for once they no longer see the figure."""
    out = {"id": str(row["id"]), "owner": row["owner"], "widget": row["widget"], "kpi": row["kpi"], "slice": row["slice"],
           "op": row["op"], "value": row["value"], "frequency": row["frequency"], "alsoTell": row["also_tell"],
           "channels": row["channels"], "status": row["status"], **lifecycle.lifecycle_of(row)}
    if row["source"]:
        out["source"] = row["source"]
    if not figures.sees(actor, row["kpi"], place(row["slice"])):
        del out["value"]
    return out


def read(actor: Actor, widget: str, slice_: str) -> float | None:
    """The figure the alert is on, as this person reads it: a tile's own when it is asked for as it is drawn."""
    w = figures.widget(actor, widget)
    with acting_as(actor):
        if w["type"] == "kpi" and place(slice_) == figures.GROUP:
            found = figures.widget_data(actor, widget)["figure"]
        else:
            found = figures.figure(actor, w["kpi"], place(slice_))
    return None if found["value"] is None else float(found["value"])


def alerts(actor: Actor) -> list[dict]:
    return [present(r, actor) for r in all_rows("""SELECT * FROM di.lens_alerts WHERE owner=:me AND deleted_at IS NULL
                                            ORDER BY created_at, id""", {"me": actor.id})]


def may_hear(people: Directory, person: str, kpi: str, where: str, rows) -> bool:
    """Whether a person's access covers the figure the alert's owner reads: at `where` (see `subject`), on `rows`."""
    return figures.sees_rows(people.actor(person), kpi, where, rows)


def hears(people: Directory, row: Mapping, person: str) -> str | None:
    """Where an alert's figure is, when this person may be told of it; None when they may not, or it is gone."""
    owner = people.actor(row["owner"])
    try:
        where = subject(figures.widget(owner, row["widget"]), row["slice"])
    except DataError:           # its tile is gone, or closed to its owner
        return None
    return where if may_hear(people, person, row["kpi"], where, figures.rows_seen(owner, row["kpi"], where)) else None


def _still(actor: Actor, told: list[Mapping]) -> list[Mapping]:
    rows = {str(r["id"]): r for r in all_rows("SELECT * FROM di.lens_alerts WHERE id::text = ANY(:ids) AND deleted_at IS NULL",
                                              {"ids": [r["object_id"] for r in told]})}
    people = Directory()
    people.actors[actor.id] = actor
    return [t for t in told if (row := rows.get(t["object_id"])) and actor.id in (row["owner"], *row["also_tell"])
            and hears(people, row, actor.id)]


attention.register_still("alert", _still)


def recipients(actor: Actor, widget: str, slice_: str) -> list[str]:
    """Who may be told about this figure here: the people the app has met whose access covers it."""
    w = figures.widget(actor, widget)
    where, people = subject(w, slice_), Directory()
    rows = figures.rows_seen(actor, w["kpi"], where)
    if rows == ():
        raise DataError("out_of_scope", "This figure is outside your access.")
    return [r["id"] for r in access.known_people() if r["id"] != actor.id and may_hear(people, r["id"], w["kpi"], where, rows)]


def check(actor: Actor, widget: Mapping, slice_: str, also_tell: Iterable[str], channels: Iterable[str]) -> None:
    kpi, where = widget["kpi"], subject(widget, slice_)
    rows = figures.rows_seen(actor, kpi, where)
    if rows == ():
        raise DataError("out_of_scope", "This figure is outside your access.")
    if not list(channels):
        raise DataError("invalid", "Choose at least one way to be told.")
    people = Directory()
    if refused := [p for p in also_tell if not may_hear(people, p, kpi, where, rows)]:
        names = ", ".join(people.known.get(p, {}).get("name") or p for p in refused)
        raise DataError("out_of_scope", f"{names} cannot be told: their access does not cover this figure.")


def create(conn, actor: Actor, body: Mapping) -> dict:
    source = body.get("source")
    if source:
        held = conn.execute(text("""SELECT * FROM di.lens_alerts WHERE owner=:me AND deleted_at IS NULL
                                    AND source->>'statement'=:s"""),
                            {"me": actor.id, "s": source["statement"]}).mappings().first()
        if held:
            return present(held, actor)
    w = figures.widget(actor, body["widget"])
    check(actor, w, body["slice"], body["alsoTell"], body["channels"])
    base = read(actor, body["widget"], body["slice"]) if body["op"] == "changes_by" else None
    row = conn.execute(text("""INSERT INTO di.lens_alerts(owner,widget,title,kpi,slice,op,value,frequency,also_tell,channels,
                                  source,base_value,created_by)
                               VALUES(:me,:widget,:title,:kpi,:slice,:op,:value,:frequency,CAST(:also AS jsonb),
                                  CAST(:channels AS jsonb),CAST(:source AS jsonb),:base,:me) RETURNING *"""),
                       {"me": actor.id, "widget": body["widget"], "title": f"Alert on {w['title']}", "kpi": w["kpi"],
                        "slice": body["slice"], "op": body["op"], "value": body["value"], "frequency": body["frequency"],
                        "also": json.dumps(list(dict.fromkeys(body["alsoTell"]))),
                        "channels": json.dumps(list(dict.fromkeys(body["channels"]))),
                        "source": json.dumps(source) if source else None, "base": base}).mappings().one()
    audit.record(conn, "alert.created", "alert", row["id"], after=kept(row))
    return present(row, actor)


def kept(row: Mapping) -> dict:
    """What the audit log keeps of an alert: not the value it waits for."""
    return {k: row[k] for k in ("widget", "kpi", "slice", "op", "frequency", "also_tell", "channels", "status")}


def mine(conn, actor: Actor, alert_id: str, version: int | None = None, deleted: bool = False) -> dict:
    row = lifecycle.fetch(conn, "alert", alert_id, include_deleted=deleted, for_update=True)
    if row is None:
        raise DataError("not_found", "No such alert.")
    ensure_owner(actor, row["owner"])
    if version is not None:
        check_version(row, version, lambda r: present(r, actor))
    return row


def update(conn, actor: Actor, alert_id: str, patch: Mapping, version: int) -> dict:
    row = mine(conn, actor, alert_id, version)
    if patch.get("widget") not in (None, row["widget"]):
        raise DataError("invalid", "An alert stays on its figure. Make a new one for another.")
    patch = {k: v for k, v in patch.items() if v is not None and k in COLUMNS}
    after = {k: patch.get(k, row[c]) for k, c in COLUMNS.items()}
    if set(patch) - {"status"}:
        check(actor, figures.widget(actor, row["widget"]), after["slice"], after["alsoTell"], after["channels"])
    values = {COLUMNS[k]: json.dumps(v) if k in ("alsoTell", "channels") else v for k, v in patch.items()}
    if any(k in patch and patch[k] != row[COLUMNS[k]] for k in AFRESH):
        values |= {"met_loads": 0, "told_crossing": False,
                   "base_value": read(actor, row["widget"], after["slice"]) if after["op"] == "changes_by" else None}
    sets = ", ".join(f"{k}=CAST(:{k} AS jsonb)" if k in ("also_tell", "channels") else f"{k}=:{k}" for k in values)
    new = conn.execute(text(f"""UPDATE di.lens_alerts SET {sets + ', ' if sets else ''}version=version+1, updated_at=now()
                                WHERE id=:id RETURNING *"""), {**values, "id": alert_id}).mappings().one()
    action = {"on": "alert.resumed", "paused": "alert.paused"}.get(patch.get("status"), "alert.updated")
    audit.record(conn, action, "alert", alert_id, before=kept(row), after=kept(new))
    return present(new, actor)


def remove(conn, actor: Actor, alert_id: str, version: int) -> dict:
    mine(conn, actor, alert_id)
    return lifecycle.soft_delete(conn, "alert", alert_id, version, lambda r: present(r, actor))


def restore(conn, actor: Actor, alert_id: str) -> dict:
    mine(conn, actor, alert_id, deleted=True)
    return present(lifecycle.restore(conn, "alert", alert_id), actor)


# -- on a load --------------------------------------------------------------------------------
def met(row: Mapping, value: float) -> bool:
    if row["op"] == "below":
        return value < row["value"]
    if row["op"] == "above":
        return value > row["value"]
    return row["base_value"] is not None and abs(value - row["base_value"]) >= row["value"]


def after_load(row: Mapping, value: float) -> dict:
    """The alert's counters after a load. It is due to be told when it is met on two loads and was not told yet."""
    if not met(row, value):
        return {"met_loads": 0, "told_crossing": False, "base_value": row["base_value"]}
    return {"met_loads": row["met_loads"] + 1, "told_crossing": row["told_crossing"], "base_value": row["base_value"]}


def due(row: Mapping) -> bool:
    return row["status"] == "on" and row["met_loads"] >= 2 and not row["told_crossing"]


DIRECTION = {"below": "is below its alert line", "above": "is above its alert line",
             "changes_by": "has moved by more than its alert allows"}
