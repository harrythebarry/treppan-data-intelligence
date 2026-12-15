"""What happens after a load's lens runs have ended, once a load.

The worker's clock (`due`) finds the active load whose lens runs have all ended and queues one `lens_follow` job for it
(`app.platform.schedule`, `app.platform.job_kinds`). The job (as system:schedule, so nobody's access narrows what is computed):

1. reads: what each lens found, each tracked task's figure, each alert's figure with its owner's access;
2. writes all of it in one transaction, with the load's row in di.lens_loads, so a load counts once however often it runs;
3. with the day's first load only, tells people (`attention.tell`, five a day each). What a later load of the same day
   finds is in the app at once and told with the next day's first load; an alert set to "every load" does not wait.

A load older than the newest one followed changes nothing: putting an old load back cannot rewind a signal."""

from __future__ import annotations

import json
import logging
from collections.abc import Mapping

from sqlalchemy import text

from app import db, jobs
from app.db import all_rows, engine, one
from app.domain import model_for
from app.modules.figures import service as figures
from app.modules.home.service import finance_view
from app.modules.tasks import verify
from app.platform.job_kinds import register_job
from app.platform.schedule import register

from . import alerts, attention, audience, evaluate, signals, watches
from .catalogue import ensure_shipped
from .words import plain

logger = logging.getLogger(__name__)
KIND, WATCH_KIND = "lens_follow", "lens_watch"
TRIES = 3


# -- the clock --------------------------------------------------------------------------------
def due() -> str | None:
    """Queue the follow-up of the active load when its lens runs have ended and it has none."""
    pub = db.publication()
    if not pub or one("SELECT 1 FROM di.lens_loads WHERE publication_id=:p AND finished_at IS NOT NULL", {"p": pub["id"]}):
        return None
    runs = one("""SELECT count(*) AS all_of, count(*) FILTER (WHERE status IN ('queued','running','retrying')) AS waiting
                  FROM ops.jobs WHERE kind='lens_run' AND publication_id=:p""", {"p": pub["id"]})
    if not runs["all_of"] or runs["waiting"]:
        return None
    failed = one("""SELECT count(*) AS n FROM ops.jobs WHERE kind=:k AND publication_id=:p AND status='failed'""",
                 {"k": KIND, "p": pub["id"]})["n"]
    if failed >= TRIES:
        return None
    return jobs.submit(KIND, {"lens_id": "@follow"}, idempotency_key=f"{pub['id']}:{failed}", pinned_pub=pub)["job_id"]


def live_watches() -> str | None:
    """Queue one look at the live watches, unless the last is still to run."""
    if not one("SELECT 1 FROM di.lens_watches WHERE frequency='live' AND deleted_at IS NULL LIMIT 1") or not db.publication():
        return None
    if one("SELECT 1 FROM ops.jobs WHERE kind=:k AND status IN ('queued','running','retrying')", {"k": WATCH_KIND}):
        return None
    return jobs.submit(WATCH_KIND, {})["job_id"]


def snoozes() -> int:
    with engine().begin() as conn:
        return signals.end_snoozes(conn)


# -- the job ----------------------------------------------------------------------------------
def observe(pub, model, rows: list[Mapping]) -> dict[str, list[dict]]:
    """What each running lens found on the load. A lens that could not be evaluated is left out: not finding out is not
    the same as finding nothing, and must never resolve a signal."""
    found = {}
    for lens in rows:
        try:
            seen = evaluate.shipped_lens(pub, model, lens["id"]) if lens["origin"] == "shipped" \
                else evaluate.app_lens(pub, model, lens)
        except Exception as error:  # noqa: BLE001
            logger.warning("lens_not_evaluated %s", json.dumps({"lens": lens["id"], "error_type": type(error).__name__}))
            continue
        if seen is not None:
            found[lens["id"]] = seen
    return found


def alert_values(people: audience.Directory) -> dict[str, float]:
    """{alert id: its figure}, each read with its owner's access as it is now."""
    out = {}
    for row in all_rows("SELECT * FROM di.lens_alerts WHERE status='on' AND deleted_at IS NULL ORDER BY id"):
        try:
            actor = people.actor(row["owner"])
            if not figures.sees(actor, row["kpi"], alerts.place(row["slice"])):
                continue
            value = alerts.read(actor, row["widget"], row["slice"])
        except Exception as error:  # noqa: BLE001
            logger.warning("alert_not_read %s", json.dumps({"alert": str(row["id"]), "error_type": type(error).__name__}))
            continue
        if value is not None:
            out[str(row["id"])] = value
    return out


def run(payload, pub, job, model, emit) -> dict:
    load = str(pub["id"])
    active = db.publication()
    if not active or str(active["id"]) != load:
        return {"skipped": "another load is active"}        # its own follow-up comes
    semantic = model_for(pub["semantic_version"])
    with engine().begin() as conn:
        ensure_shipped(conn, semantic)
    newest = one("SELECT max(as_of) AS as_of FROM di.lens_loads")["as_of"]
    counts = {"signals": 0, "tasks": 0, "alerts": 0, "told": 0}
    if not one("SELECT 1 FROM di.lens_loads WHERE publication_id=:p", {"p": load}):
        if newest is not None and pub["as_of"] < newest:
            note_load(pub, finished=True)
            return {"skipped": "an older load"}
        emit("evaluating", {})
        counts |= take_in(pub, semantic)
    emit("telling", {})
    counts["told"] = tell(pub)
    with engine().begin() as conn:
        conn.execute(text("UPDATE di.lens_loads SET finished_at=now() WHERE publication_id=:p"), {"p": load})
    return counts


def note_load(pub, finished: bool = False, conn=None) -> bool:
    """Write the load down; False when it already was. It is the day's first when no other load came before it today."""
    if conn is None:
        with engine().begin() as own:
            return note_load(pub, finished, own)
    conn.execute(text("SELECT pg_advisory_xact_lock(hashtext('lens-loads'))"))
    day = attention.today()
    return bool(conn.execute(text("""INSERT INTO di.lens_loads(publication_id,as_of,day,first_of_day,finished_at)
        VALUES(:p,:a,:d,NOT :f AND NOT EXISTS (SELECT 1 FROM di.lens_loads WHERE day=:d AND first_of_day),
               CASE WHEN :f THEN now() END)
        ON CONFLICT DO NOTHING"""), {"p": pub["id"], "a": pub["as_of"], "d": day, "f": finished}).rowcount)


def take_in(pub, model) -> dict:
    """Read everything, then write it in one transaction with the load's row."""
    people = audience.Directory()
    rows = all_rows("SELECT * FROM di.lens_lenses WHERE status='active' AND deleted_at IS NULL ORDER BY id")
    found = observe(pub, model, rows)
    values = alert_values(people)
    checks = verify.read_all(pub)
    names = signals.names_now()

    def owner_of(observation: Mapping) -> str | None:
        """The KPI's owner who can read it, else the CFO."""
        def may_read(actor) -> bool:
            return signals.readable(actor, observation, names)
        team = audience.owners_of(people, model.measures[observation["kpi"]]["owner"], may_read)
        return next(iter(team or audience.owners_of(people, "CFO", may_read)), None)

    owners = {id(o): owner_of(o) for seen in found.values() for o in seen}
    with engine().begin() as conn:
        if not note_load(pub, conn=conn):
            return {}
        for lens in rows:
            if lens["id"] not in found:
                continue
            signals.advance(conn, lens, pub, found[lens["id"]], lambda o: owners[id(o)])
            conn.execute(text("UPDATE di.lens_lenses SET holds=:h, checked_publication_id=:p WHERE id=:id"),
                         {"h": not found[lens["id"]], "p": pub["id"], "id": lens["id"]})
        for row in conn.execute(text("SELECT * FROM di.lens_alerts WHERE id::text = ANY(:ids) FOR UPDATE"),
                                {"ids": list(values)}).mappings().all():
            conn.execute(text("""UPDATE di.lens_alerts SET met_loads=:met_loads, told_crossing=:told_crossing,
                                    last_publication_id=:p WHERE id=:id"""),
                         {"met_loads": (after := alerts.after_load(row, values[str(row["id"])]))["met_loads"],
                          "told_crossing": after["told_crossing"], "p": pub["id"], "id": row["id"]})
        verify.write_all(conn, pub, checks)
    return {"signals": sum(map(len, found.values())), "tasks": len(checks), "alerts": len(values)}


# -- telling ----------------------------------------------------------------------------------
WHAT = {"opened": ("{headline}", "Signal", "amber"), "escalated": ("{headline}: still open", "Escalated", "red"),
        "resolved": ("{headline}: back within the objective", "Resolved", "green")}


def signal_news(people: audience.Directory, model) -> tuple[dict[str, list[attention.Item]], list[Mapping]]:
    """{person: what they hear of}, and the news it came from."""
    names = signals.names_now()
    rows = all_rows("""SELECT n.what, n.publication_id AS news_load, s.*, l.audience, l.name AS lens_name, l.status AS lens_status,
                              l.deleted_at AS lens_deleted FROM di.lens_news n
                       JOIN di.lens_signals s ON s.id=n.signal_id JOIN di.lens_lenses l ON l.id=s.lens_id
                       WHERE n.told_at IS NULL ORDER BY n.publication_id, s.id""")
    out: dict[str, list[attention.Item]] = {}
    for r in rows:
        words, kind, tone = WHAT[r["what"]]
        # What it has since become wins: no news of a signal somebody already took in hand, or whose lens is gone.
        if r["lens_deleted"] or r["lens_status"] != "active" or (
                r["state"] != "resolved" if r["what"] == "resolved" else r["state"] != "open"):
            continue
        about_source = r["about"] == "source"
        if about_source and r["what"] == "resolved":
            words = "{headline}: cleared"
        to = audience.resolve(people, r, r["kpi"], model.measures[r["kpi"]]["owner"], r["place"],
                              lambda a, row=r: signals.readable(a, row, names), _subscribers(r["lens_id"]), r["owner"])
        for person in to:
            out.setdefault(person, []).append(attention.Item(
                event_id=f"evt_signal_{r['id']}_{r['what']}_{r['news_load']}", type=f"signal.{r['what']}",
                object_type="signal", object_id=str(r["id"]), text=words.format(headline=r["headline"])[:300],
                link=f"/data/lens/{r['id']}", can_act=person == r["owner"], tone=tone, kind=kind,
                severity=4 if r["what"] == "resolved" else (3 - r["severity"]) + (0 if r["what"] == "escalated" else 1)))
    return out, rows


def _subscribers(lens_id: str) -> list[str]:
    from . import service

    return service.subscribers(lens_id)


def alert_news(people: audience.Directory, model, first_of_day: bool):
    out: dict[str, list[attention.Item]] = {}
    told = []
    for r in all_rows("SELECT * FROM di.lens_alerts WHERE deleted_at IS NULL ORDER BY id"):
        if not alerts.due(r) or (r["frequency"] == "first_load" and not first_of_day):
            continue
        told.append(r)
        where = "The group’s" if alerts.place(r["slice"]) == figures.GROUP else r["slice"]
        words = plain(f"{where} {model.measures[r['kpi']]['label']} {alerts.DIRECTION[r['op']]}")
        for person in dict.fromkeys([r["owner"], *r["also_tell"]]):
            if not alerts.may_hear(people, person, r["kpi"], r["slice"]):
                continue
            out.setdefault(person, []).append(attention.Item(
                event_id=f"evt_alert_{r['id']}_{r['last_publication_id']}", type="alert.met", object_type="alert",
                object_id=str(r["id"]), text=words[:300], link="/data/lens/alerts" if person == r["owner"] else finance_view(r["kpi"], model),
                severity=1, can_act=person == r["owner"], kind="Alert", channels=tuple(r["channels"]),
                bundle=r["frequency"] == "first_load"))
    return out, told


def tell(pub) -> int:
    """Tell people about this load. Safe to run again: each piece of news has its own id."""
    row = one("SELECT * FROM di.lens_loads WHERE publication_id=:p", {"p": pub["id"]})
    first, people, model = row["first_of_day"], audience.Directory(), model_for(pub["semantic_version"])
    news, rows = signal_news(people, model) if first else ({}, [])
    crossed, met_alerts = alert_news(people, model, first)
    for person, items in crossed.items():
        news.setdefault(person, []).extend(items)
    told = 0
    with engine().begin() as conn:
        for person in sorted(news):
            told += len(attention.tell(conn, person, news[person], row["day"]))
        for r in rows:
            conn.execute(text("""UPDATE di.lens_news SET told_at=now() WHERE signal_id=:s AND what=:w AND publication_id=:p"""),
                         {"s": r["id"], "w": r["what"], "p": r["news_load"]})
        for r in met_alerts:
            moved = r["op"] == "changes_by"     # it starts again from where the figure is now
            conn.execute(text("UPDATE di.lens_alerts SET told_crossing=NOT :m, met_loads=CASE WHEN :m THEN 0 ELSE met_loads END "
                              "WHERE id=:id"), {"m": moved, "id": r["id"]})
    for r in met_alerts:
        if r["op"] == "changes_by":
            rebase(people, r)
    return told + (watches.run("digest") if first else 0)


def rebase(people: audience.Directory, row: Mapping) -> None:
    value = alerts.read(people.actor(row["owner"]), row["widget"], row["slice"])
    with engine().begin() as conn:
        conn.execute(text("UPDATE di.lens_alerts SET base_value=:v WHERE id=:id"), {"v": value, "id": row["id"]})


def run_watches(payload, pub, job, model, emit) -> dict:
    return {"told": watches.run("live")}


register_job(KIND, run)
register_job(WATCH_KIND, run_watches)
register("lens.follow", due)
register("lens.snoozes", snoozes)
register("lens.live_watches", live_watches, every=600)
