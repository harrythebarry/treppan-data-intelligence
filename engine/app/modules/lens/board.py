"""What Data Lens puts on Home, and the Monday page: what moved, what is open, which tasks wait for their figure."""

from __future__ import annotations

from sqlalchemy import text

from app.db import all_rows, engine, one
from app.modules.figures import service as figures
from app.platform.actor import Actor

from . import attention, signals


def card(actor: Actor) -> dict:
    found = signals.find(actor, "open") if "lens" in actor.parts else []
    waiting = [s for s in found if signals.state_of(s) != "acknowledged"]
    return {"count": len(waiting), "label": f"{len(waiting)} open signal{'' if len(waiting) == 1 else 's'}" if waiting
            else "No open signals", "headline": waiting[0]["headline"] if waiting else ""}


def needs(actor: Actor) -> list[dict]:
    if "lens" not in actor.parts:
        return []
    out = [{"id": f"signal-{s['id']}", "module": "lens", "title": s["headline"], "detail": "A signal of yours is waiting",
            "due": "Now" if s["escalated_at"] else "", "urgent": bool(s["escalated_at"]), "to": f"/data/lens/{s['id']}"}
           for s in signals.find(actor, "open", mine=True) if signals.state_of(s) != "acknowledged"]
    if "lensManage" in actor.parts:
        out += [{"id": f"lens-{r['id']}", "module": "lens", "title": f"Approve the lens “{r['name']}”",
                 "detail": "It runs from the next load once approved", "due": "", "urgent": False, "to": "/data/lens/lenses"}
                for r in all_rows("""SELECT id, name, kpi FROM di.lens_lenses WHERE status='proposed' AND deleted_at IS NULL
                                     ORDER BY created_at""") if figures.sees(actor, r["kpi"])]
    return out


def daily(actor: Actor) -> list[dict]:
    """What they were told today, as far as they may still read it."""
    with engine().connect() as conn:
        told = attention.still_told(conn, actor)
    out = []
    for r in told:
        out.append({"id": r["event_id"], "kind": r["kind"], "tone": r["tone"], "text": r["text"], "to": r["link"],
                    "severity": r["severity"], "canAct": r["can_act"]})
    return out


def counts(actor: Actor) -> dict:
    row = one("""SELECT (SELECT count(*) FROM di.lens_alerts WHERE owner=:me AND deleted_at IS NULL AND status='on') AS alerts,
                        (SELECT count(*) FROM di.lens_watches WHERE owner=:me AND deleted_at IS NULL) AS watches""",
              {"me": actor.id})
    return {"alerts": row["alerts"], "watches": row["watches"]}


def monday(actor: Actor) -> dict:
    """The week's page: what the last two loads moved on KPIs this person sees, their open signals, and the tasks that
    are done while their figure is not. Ids, names and directions; the screens draw the figures from their own reads."""
    from app.modules.tasks import service as tasks

    pub = figures.active_load()
    with engine().connect() as conn:
        events = conn.execute(text("""SELECT DISTINCT ON (e.signal_id) e.signal_id, e.action, e.at FROM di.lens_signal_events e
                                      WHERE e.publication_id IS NOT NULL AND e.at > now() - interval '7 days'
                                      ORDER BY e.signal_id, e.id DESC""")).mappings().all()
        fresh = {str(r["signal_id"]): r["action"] for r in events}
        loads = {str(p) for p in conn.execute(text("""SELECT publication_id FROM di.lens_loads
                                                      WHERE finished_at > now() - interval '7 days'""")).scalars()}
    readable = signals.find(actor)
    moved = [{"signal": str(s["id"]), "kpi": s["kpi"], "slice": s["slice"], "headline": s["headline"],
              "change": fresh.get(str(s["id"])) or "opened"}
             for s in readable if str(s["id"]) in fresh or str(s["first_publication_id"]) in loads]
    open_now = [s for s in readable if signals.state_of(s) in signals.OPEN]
    waiting = [t for t in tasks.tracked_tasks(actor, open_=True) if t["state"] == "awaiting_evidence"]
    return {"load": figures.present_load(pub), "moved": moved, "signals": signals.present(open_now, actor), "tasks": waiting}


def _signals_still(actor: Actor, rows: list) -> list:
    names = signals.names_now()
    return [r for r in rows if (row := signals.row_of(r["object_id"])) and signals.readable(actor, row, names)]


attention.register_still("signal", _signals_still)
