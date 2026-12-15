"""A signal's life: what a load does to it (`advance`), what a person does to it (`move`), and who may read it.

    new -> persisting (the next load finds it too) -> escalated (after the lens's days, or when it got worse)
    acknowledged | snoozed until a day | dismissed with a reason, by a person; reopened by a person
    resolved when two loads in a row no longer find it; lens_removed while its lens is deleted

A signal shows from its first load. It is news only once a second load agrees (docs/ARCHITECTURE.md section 8)."""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping
from datetime import UTC, datetime, timedelta

from sqlalchemy import text

from app import db
from app.db import all_rows, one
from app.lenses import project_names, visible
from app.modules.figures import service as figures
from app.modules.figures.domains import domains_of_measures, rows_open
from app.platform import audit
from app.platform.actor import Actor, record_read
from app.platform.errors import DataError

from .evaluate import series_labels

HANDS = ("open", "acknowledged", "snoozed")        # still in someone's hands
OPEN = ("new", "persisting", "escalated")


def now() -> datetime:
    return datetime.now(UTC)


def state_of(row: Mapping, at: datetime | None = None) -> str:
    """The state people see."""
    if row["state"] == "snoozed" and row["snoozed_until"] and row["snoozed_until"] > (at or now()):
        return "snoozed"
    if row["state"] not in ("open", "snoozed"):
        return row["state"]
    return "escalated" if row["escalated_at"] else "persisting" if row["loads"] > 1 else "new"


def add_event(conn, row: Mapping, action: str, by: str | None = None, reason: str | None = None, until=None,
              publication_id=None, at: datetime | None = None) -> None:
    conn.execute(text("""INSERT INTO di.lens_signal_events(signal_id,action,at,by_person,reason,until,state,publication_id)
                         VALUES(:s,:a,COALESCE(:at,now()),:by,:r,:u,:st,:p)"""),
                 {"s": row["id"], "a": action, "at": at, "by": by, "r": reason, "u": until, "st": state_of(row),
                  "p": publication_id})


def news(conn, signal_id, what: str, publication_id) -> None:
    conn.execute(text("""INSERT INTO di.lens_news(signal_id,what,publication_id) VALUES(:s,:w,:p) ON CONFLICT DO NOTHING"""),
                 {"s": signal_id, "w": what, "p": publication_id})


def save(conn, row: Mapping, **values) -> dict:
    sets = ", ".join(f"{k}=CAST(:{k} AS jsonb)" if k in ("series", "place", "measures") else f"{k}=:{k}" for k in values)
    params = {k: json.dumps(v) if k in ("series", "place", "measures") else v for k, v in values.items()}
    return dict(conn.execute(text(f"UPDATE di.lens_signals SET {sets}, updated_at=now() WHERE id=:id RETURNING *"),
                             {**params, "id": row["id"]}).mappings().one())


# -- what a load does ----------------------------------------------------------------------
def advance(conn, lens: Mapping, pub: Mapping, found: Iterable[Mapping], owner_of) -> None:
    """Carry a lens's signals from the loads before to this one. `found`: its observations on this load, all of them.
    `owner_of(observation)`: the person a new signal is given to. Running it twice for a load changes nothing."""
    load = str(pub["id"])
    seen_at = datetime.combine(pub["as_of"], datetime.min.time(), UTC)
    held = {r["fingerprint"]: dict(r) for r in conn.execute(text(
        "SELECT * FROM di.lens_signals WHERE lens_id=:l FOR UPDATE"), {"l": lens["id"]}).mappings()}
    found = {o["key"]: o for o in found}
    for key, o in found.items():
        facts = {"kpi": o["kpi"], "slice": o["slice"], "place": o["place"], "measures": o["measures"],
                 "headline": o["headline"], "about": o["about"], "measure": o["measure"], "month": o["month"],
                 "value": o["value"], "objective": o["objective"], "series": o["series"], "severity": o["severity"],
                 "finding_id": o["finding_id"]}
        row = held.get(key)
        if row is None:
            conn.execute(text("""INSERT INTO di.lens_signals(lens_id,fingerprint,finding_id,kpi,slice,place,measures,headline,
                                    about,measure,month,value,objective,series,severity,owner,since,first_publication_id,
                                    last_publication_id)
                                 VALUES(:lens,:key,:finding_id,:kpi,:slice,CAST(:place AS jsonb),CAST(:measures AS jsonb),
                                    :headline,:about,:measure,:month,:value,:objective,CAST(:series AS jsonb),:severity,
                                    :owner,:since,:load,:load)"""),
                         {**facts, "place": json.dumps(o["place"]), "measures": json.dumps(o["measures"]),
                          "series": json.dumps(o["series"]), "lens": lens["id"], "key": key, "owner": owner_of(o),
                          "since": seen_at, "load": load})
            continue
        if str(row["last_publication_id"]) == load:
            save(conn, row, **facts)
            continue
        worse = o["severity"] > row["severity"]
        back = row["state"] == "resolved" or (row["state"] == "dismissed" and (worse or o.get("grown")))
        if back:
            row = save(conn, row, **facts, state="open", loads=1, since=seen_at, escalated_at=None, dismissed_reason=None,
                       snoozed_until=None, quiet_publication_id=None, last_publication_id=load)
            add_event(conn, row, "reopened", publication_id=load)
            continue
        first_agreed = row["loads"] == 1
        row = save(conn, row, **facts, loads=row["loads"] + 1, last_publication_id=load, quiet_publication_id=None)
        if row["state"] == "open" and not row["escalated_at"] and (
                worse or seen_at - row["since"] >= timedelta(days=lens["escalate_after_days"])):
            row = save(conn, row, escalated_at=now())
            add_event(conn, row, "escalated", publication_id=load)
            news(conn, row["id"], "escalated", load)
        elif row["state"] == "open" and first_agreed:
            news(conn, row["id"], "opened", load)
    for key, row in held.items():
        if key in found or row["state"] not in (*HANDS, "dismissed"):
            continue
        if row["quiet_publication_id"] is None:
            save(conn, row, quiet_publication_id=load)
        elif str(row["quiet_publication_id"]) != load:
            told = row["state"] != "dismissed" and row["loads"] > 1
            row = save(conn, row, state="resolved", last_publication_id=load, snoozed_until=None)
            add_event(conn, row, "resolved", publication_id=load)
            if told:
                news(conn, row["id"], "resolved", load)


def end_snoozes(conn) -> int:
    """A snooze that ran out: the signal is open again."""
    rows = conn.execute(text("""UPDATE di.lens_signals SET state='open', snoozed_until=NULL, updated_at=now()
                                WHERE state='snoozed' AND snoozed_until<=now() RETURNING *""")).mappings().all()
    for row in rows:
        add_event(conn, row, "reopened")
    return len(rows)


def close_for_lens(conn, lens_id: str, by: str) -> None:
    """Deleting a lens closes its signals, which keep their history."""
    for row in conn.execute(text("""UPDATE di.lens_signals SET state_before=state, state='lens_removed', updated_at=now()
                                    WHERE lens_id=:l AND state = ANY(:s) RETURNING *"""),
                            {"l": lens_id, "s": list(HANDS)}).mappings().all():
        add_event(conn, row, "lens_removed", by)


def reopen_for_lens(conn, lens_id: str, by: str) -> None:
    for row in conn.execute(text("""UPDATE di.lens_signals SET state=COALESCE(state_before,'open'), state_before=NULL,
                                    updated_at=now() WHERE lens_id=:l AND state='lens_removed' RETURNING *"""),
                            {"l": lens_id}).mappings().all():
        add_event(conn, row, "lens_restored", by)


# -- who may read ---------------------------------------------------------------------------
def rows_for(actor: Actor, row: Mapping):
    return rows_open(actor, domains_of_measures([row["kpi"], *row["measures"]]))


def readable(actor: Actor, row: Mapping, names: Mapping | None = None) -> bool:
    """Whether this person may read the signal: every figure it speaks of is open to them where it is. A change in a
    source belongs to no place: it needs the figure open somewhere."""
    if actor.kind == "system":
        return True
    if "lens" not in actor.parts:
        return False
    rows = rows_for(actor, row)
    if rows == ():
        return False
    return row["about"] == "source" or visible({"slice": row["place"]}, rows, names)


def names_now() -> dict:
    return project_names(figures.active_load())


def fetch(conn, actor: Actor, signal_id: str, lock: bool = False) -> dict:
    """A signal this person may read, or not_found: being told "forbidden" would say that it exists."""
    row = conn.execute(text("SELECT * FROM di.lens_signals WHERE id::text=:id" + (" FOR UPDATE" if lock else "")),
                       {"id": signal_id}).mappings().first()
    if row is None or not readable(actor, row, names_now()):
        raise DataError("not_found", "No such signal.")
    return dict(row)


def find(actor: Actor, state: str | None = None, lens: str | None = None, mine: bool = False) -> list[dict]:
    names, at = names_now(), now()
    rows = all_rows("""SELECT * FROM di.lens_signals WHERE (CAST(:l AS text) IS NULL OR lens_id=:l)
                       AND (NOT :mine OR owner=:me) ORDER BY severity DESC, since, id""",
                    {"l": lens, "mine": mine, "me": actor.id})
    wanted = (*OPEN, "acknowledged") if state == "open" else (state,) if state else None
    return [dict(r) for r in rows if (wanted is None or state_of(r, at) in wanted) and readable(actor, r, names)]


def present(rows: Iterable[Mapping], actor: Actor, conn=None) -> list[dict]:
    rows = list(rows)
    events: dict = {}
    for e in all_rows("SELECT * FROM di.lens_signal_events WHERE signal_id = ANY(:ids) ORDER BY id",
                      {"ids": [r["id"] for r in rows]}, conn):
        events.setdefault(e["signal_id"], []).append(e)
    out, loads, pubs = [], db.publications(), {}
    for r in rows:
        record_read(domains_of_measures([r["kpi"], *r["measures"]]), rows_for(actor, r))
        s = {"id": str(r["id"]), "lens": r["lens_id"], "slice": r["slice"], "kpi": r["kpi"], "severity": r["severity"],
             "state": state_of(r), "headline": r["headline"], "since": r["since"], "loads": r["loads"],
             "owner": r["owner"] or "", "about": r["about"],
             "history": [{k: v for k, v in {"action": e["action"], "at": e["at"], "by": e["by_person"], "reason": e["reason"],
                                            "until": e["until"], "state": e["state"]}.items() if v is not None}
                         for e in events.get(r["id"], [])]}
        if r["series"]:
            s["series"] = [float(v) for v in r["series"]]
            if r["state"] != "resolved":        # a resolved signal was last looked at on a load its series is not from
                load = str(r["last_publication_id"])
                pubs[load] = pubs.get(load) or db.publication(load)
                s["seriesLabels"] = series_labels(r["kpi"], r["measure"], len(s["series"]), pubs[load], loads)
        if r["objective"] is not None:
            s["objective"] = float(r["objective"])
        for key, column in (("measure", "measure"), ("dismissedReason", "dismissed_reason")):
            if r[column]:
                s[key] = r[column]
        if s["state"] == "snoozed":
            s["snoozedUntil"] = r["snoozed_until"]
        if r["quiet_publication_id"] and r["state"] in HANDS:
            s["clearing"] = True        # the last load no longer found it; it resolves if the next agrees
        out.append(s)
    return out


# -- what a person does ---------------------------------------------------------------------
MOVES = {"acknowledge": ("acknowledged", OPEN), "dismiss": ("dismissed", (*OPEN, "acknowledged")),
         "snooze": ("snoozed", (*OPEN, "acknowledged")), "reopen": ("open", ("acknowledged", "snoozed", "dismissed"))}
DONE = {"acknowledge": "acknowledged", "dismiss": "dismissed", "snooze": "snoozed", "reopen": "reopened"}
ENGINE_STATUS = {"acknowledged": "acknowledged", "dismissed": "dismissed", "open": "open"}


def move(conn, actor: Actor, signal_id: str, what: str, reason: str | None = None, until: datetime | None = None) -> dict:
    if what == "dismiss" and not (reason or "").strip():
        raise DataError("needs_reason", "Say why this is dismissed.")
    if what == "snooze" and (until is None or until <= now()):
        raise DataError("invalid", "Choose a day after today.")
    row = fetch(conn, actor, signal_id, lock=True)
    before, (state, allowed) = state_of(row), MOVES[what]
    if before not in allowed:
        raise DataError("invalid", f"This signal is {before.replace('_', ' ')}: it cannot be {DONE[what]} now.")
    reason = reason.strip() if reason else None
    row = save(conn, row, state=state, dismissed_reason=reason if state == "dismissed" else None,
               snoozed_until=until if state == "snoozed" else None)
    add_event(conn, row, DONE[what], actor.id, reason, until)
    mirror(conn, row, reason)
    audit.record(conn, f"signal.{DONE[what]}", "signal", signal_id, before={"state": before},
                 after={"state": state_of(row)}, reason=reason)
    return present([row], actor, conn)[0]


def mirror(conn, row: Mapping, reason: str | None) -> None:
    """The morning brief still reads app.findings: what people decide here holds there too."""
    status = ENGINE_STATUS.get(row["state"])
    if not row["finding_id"] or status is None:
        return
    conn.execute(text("""UPDATE app.findings SET status=:s, dismissed_reason=CASE WHEN :s='dismissed' THEN 'other' END,
                            dismissed_note=:n, dismissed_impact_aed=CASE WHEN :s='dismissed' THEN impact_aed END,
                            surfaced_publication_id=CASE WHEN :s='dismissed' THEN NULL ELSE surfaced_publication_id END,
                            updated_at=now() WHERE id=:id AND status<>'resolved'"""),
                 {"s": status, "n": reason, "id": row["finding_id"]})


def row_of(signal_id: str) -> dict | None:
    found = one("SELECT * FROM di.lens_signals WHERE id::text=:id", {"id": signal_id})
    return dict(found) if found else None
