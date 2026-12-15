"""Lenses: the shipped ones and those made in the app. Each holds one KPI to a goal.

A shipped lens's rule lives in code, so here it can be paused and its audience, escalation and name changed; its KPI,
goal and slice cannot, and it cannot be deleted. A lens made in the app is proposed unless its maker may manage lenses,
runs from the next load once approved, and can be deleted: its signals close as "lens removed" and come back with it."""

from __future__ import annotations

import json
from collections.abc import Mapping

from sqlalchemy import text

from app.db import all_rows, engine
from app.domain import model_for
from app.modules.figures import service as figures
from app.modules.figures.domains import sees_measure
from app.platform import audit, lifecycle
from app.platform.actor import Actor
from app.platform.errors import DataError
from app.platform.http import check_version
from app.platform.outbox import guard_words

from . import signals
from .catalogue import GROUPS, ensure_shipped
from .evaluate import layer_of

lifecycle.register("lens", "di.lens_lenses", is_record="origin='shipped'", name_column="name")

JSON = ("goal", "watches", "rule", "audience")
FIELDS = {"name": "name", "objective": "objective", "kind": "kind", "watches": "watches", "rule": "rule", "slice": "slice",
          "audience": "audience", "escalateAfterDays": "escalate_after_days", "owner": "owner"}
IN_CODE = {"objective", "kind", "watches", "rule", "slice", "kpi", "goal", "owner"}


def model_now():
    return model_for(figures.active_load()["semantic_version"])


def shipped_ready() -> None:
    model = model_now()
    with engine().begin() as conn:
        ensure_shipped(conn, model)


def manages(actor: Actor) -> bool:
    return "lensManage" in actor.parts


def present(row: Mapping, actor: Actor) -> dict:
    """A lens as this person sees it: without its numbers unless they have View on its KPI. A task of theirs opens its
    own figure and not the line somebody holds it to."""
    goal, rule = dict(row["goal"]), dict(row["rule"])
    if not sees_measure(actor, row["kpi"]):
        goal.pop("value", None)
        rule.pop("threshold", None)
    return {"id": row["id"], "name": row["name"], "objective": row["objective"], "kind": row["kind"], "kpi": row["kpi"],
            "goal": goal, "watches": row["watches"], "rule": rule, "slice": row["slice"], "audience": row["audience"],
            "escalateAfterDays": row["escalate_after_days"], "owner": row["owner"], "status": row["status"],
            "holds": row["holds"], "shipped": row["origin"] == "shipped", "checked": row["checked_publication_id"] is not None,
            **lifecycle.lifecycle_of(row)}


def lenses(actor: Actor) -> list[dict]:
    shipped_ready()
    return [present(r, actor) for r in all_rows("""SELECT * FROM di.lens_lenses WHERE deleted_at IS NULL
                                                   AND status<>'rejected' ORDER BY origin DESC, name, id""")]


def live(conn, lens_id: str, lock: bool = False) -> dict:
    row = lifecycle.fetch(conn, "lens", lens_id, for_update=lock)
    if row is None:
        raise DataError("not_found", "No such lens.")
    return row


def lens(actor: Actor, lens_id: str) -> dict:
    shipped_ready()
    with engine().connect() as conn:
        return present(live(conn, lens_id), actor)


# -- checking what was asked ------------------------------------------------------------------
def default_goal(measure: Mapping) -> dict:
    return {"op": "norise"} if measure.get("good") == "down" else {"op": "none"}


def checked(actor: Actor, wanted: Mapping, current: Mapping | None = None) -> dict:
    """The lens's fields as they will be stored, or the sentence that says what is wrong."""
    held = {k: current[c] for k, c in FIELDS.items()} | {"kpi": current["kpi"], "goal": current["goal"]} if current else {}
    out = {**held, **{k: v for k, v in wanted.items() if v is not None}}
    guard_words(out["name"], field="name")
    watched = list((out.get("watches") or {}).get("kpis") or [])
    kpi = out.get("kpi") or (watched[0] if watched else None)
    model = model_now()
    if not kpi or kpi not in model.measures:
        raise DataError("invalid", "A lens is always tied to a KPI: choose one.")
    if not figures.sees(actor, kpi):
        raise DataError("out_of_scope", "That KPI is outside your access.")
    moved = current is not None and kpi != current["kpi"]
    goal = wanted.get("goal") or (None if moved or current is None else current["goal"]) or default_goal(model.measures[kpi])
    if goal["op"] in ("min", "max") and goal.get("value") is None:
        raise DataError("invalid", "Give the objective a number, or choose a lens with no line.")
    goal = {"op": goal["op"], "value": goal["value"]} if goal["op"] in ("min", "max") else {"op": goal["op"]}
    if goal["op"] != "none" and layer_of(model, kpi, out["slice"]) is None:
        raise DataError("invalid", f"{model.measures[kpi]['label']} is not kept by {out['slice']}: choose another slice.")
    audience = {"groups": list(dict.fromkeys(g.replace("'", "’") for g in out["audience"].get("groups") or [])),
                "people": list(dict.fromkeys(out["audience"].get("people") or []))}
    if not audience["groups"] and not audience["people"]:
        raise DataError("invalid", "Choose who the lens tells.")
    if unknown := [g for g in audience["groups"] if g not in GROUPS]:
        raise DataError("invalid", f"No such audience: {', '.join(unknown)}.")
    watches = dict(out.get("watches") or {"boards": [], "kpis": [], "tables": []})
    watches["kpis"] = [kpi, *(k for k in watched if k != kpi and not (moved and k == current["kpi"]))]
    rule = {"kind": out["kind"], "text": (out.get("rule") or {}).get("text") or ""}
    if goal.get("value") is not None:
        rule["threshold"] = goal["value"]
    return {"name": out["name"].strip(), "objective": out["objective"].strip(), "kind": out["kind"], "kpi": kpi, "goal": goal,
            "watches": watches, "rule": rule, "slice": out["slice"], "audience": audience,
            "escalate_after_days": out["escalateAfterDays"], "owner": out.get("owner") or model.measures[kpi]["owner"]}


# -- changes ----------------------------------------------------------------------------------
def create(conn, actor: Actor, body: Mapping) -> dict:
    values = checked(actor, body)
    status = "active" if manages(actor) else "proposed"
    names = ", ".join(values)
    marks = ", ".join(f"CAST(:{k} AS jsonb)" if k in JSON else f":{k}" for k in values)
    row = conn.execute(text(f"""INSERT INTO di.lens_lenses({names},status,created_by) VALUES({marks},:status,:by)
                                RETURNING *"""),
                       {**jsoned(values), "status": status, "by": actor.id}).mappings().one()
    audit.record(conn, "lens.created" if status == "active" else "lens.proposed", "lens", row["id"], after=without_goal(row))
    return present(row, actor)


def jsoned(values: Mapping) -> dict:
    return {k: json.dumps(v) if k in JSON else v for k, v in values.items()}


def without_goal(row: Mapping) -> dict:
    """What the audit log keeps of a lens: not the number it holds the KPI to."""
    kept = ("name", "kind", "kpi", "slice", "audience", "escalate_after_days", "owner", "status", "version")
    return {k: row[k] for k in kept} | {"goal": row["goal"]["op"]}


def change(conn, actor: Actor, lens_id: str, version: int, values: Mapping, action: str) -> dict:
    row = live(conn, lens_id, lock=True)
    check_version(row, version, lambda r: present(r, actor))
    sets = ", ".join(f"{k}=CAST(:{k} AS jsonb)" if k in JSON else f"{k}=:{k}" for k in values)
    after = conn.execute(text(f"""UPDATE di.lens_lenses SET {sets}, version=version+1, updated_at=now() WHERE id=:id
                                  RETURNING *"""), {**jsoned(values), "id": lens_id}).mappings().one()
    audit.record(conn, f"lens.{action}", "lens", lens_id, before=without_goal(row), after=without_goal(after))
    return present(after, actor)


def may_change(actor: Actor, row: Mapping) -> None:
    if not manages(actor) and row["created_by"] != actor.id:
        raise DataError("forbidden", "Changing a lens needs “Data Lens: manage lenses”.")


def update(conn, actor: Actor, lens_id: str, body: Mapping, version: int) -> dict:
    row = live(conn, lens_id, lock=True)
    may_change(actor, row)
    check_version(row, version, lambda r: present(r, actor))
    body = {k: v for k, v in body.items() if v is not None}
    if row["origin"] == "shipped":
        return change(conn, actor, lens_id, version, shipped_changes(row, body), "updated")
    if not figures.sees(actor, row["kpi"]):
        raise DataError("out_of_scope", "That KPI is outside your access.")
    values = checked(actor, body, row)
    if values["kpi"] != row["kpi"] and conn.execute(text(
            "SELECT 1 FROM di.lens_signals WHERE lens_id=:l AND state = ANY(:s)"),
            {"l": lens_id, "s": list(signals.HANDS)}).first():
        raise DataError("invalid", "This lens has open signals on its KPI. Close them, or make a new lens for the other KPI.")
    return change(conn, actor, lens_id, version, values, "updated")


def shipped_changes(row: Mapping, body: Mapping) -> dict:
    """What can change on a shipped lens. A form sends every field back: only a changed one is refused."""
    held = {k: row[c] for k, c in FIELDS.items()} | {"kpi": row["kpi"], "goal": row["goal"]}

    def same(key) -> bool:
        a, b = body[key], held[key]
        if isinstance(a, Mapping):
            return {k: v for k, v in a.items() if v not in (None, [])} == {k: v for k, v in b.items() if v not in (None, [])}
        return a == b

    if any(k in IN_CODE and not same(k) for k in body):
        raise DataError("invalid", "A shipped lens keeps its KPI, objective and slice. Make a lens of your own to hold "
                                   "the KPI to another line.")
    values: dict = {}
    if "name" in body:
        guard_words(body["name"], field="name")
        values["name"] = body["name"]
    if "escalateAfterDays" in body:
        values["escalate_after_days"] = body["escalateAfterDays"]
    if "audience" in body:
        groups = [g.replace("'", "’") for g in body["audience"].get("groups") or []]
        if any(g not in GROUPS for g in groups) or not (groups or body["audience"].get("people")):
            raise DataError("invalid", "Choose who the lens tells.")
        values["audience"] = {"groups": groups, "people": body["audience"].get("people") or []}
    return values or {"name": row["name"]}


STEPS = {"paused": ("active", "paused"), "resumed": ("paused", "active"), "approved": ("proposed", "active")}
WORD = {"active": "a running", "paused": "a paused", "proposed": "a proposed"}


def step(conn, actor: Actor, lens_id: str, version: int, action: str) -> dict:
    row = live(conn, lens_id, lock=True)
    if action == "approved":
        if not manages(actor):
            raise DataError("forbidden", "Approving a lens needs “Data Lens: manage lenses”.")
        if not figures.sees(actor, row["kpi"]):
            raise DataError("out_of_scope", "That KPI is outside your access.")
    else:
        may_change(actor, row)
    check_version(row, version, lambda r: present(r, actor))
    before, after = STEPS[action]
    if row["status"] != before:
        raise DataError("invalid", f"Only {WORD[before]} lens can be {action}.")
    return change(conn, actor, lens_id, version, {"status": after}, action)


def remove(conn, actor: Actor, lens_id: str, version: int, rejected: bool = False) -> dict:
    row = live(conn, lens_id, lock=True)
    if rejected:
        if not manages(actor):
            raise DataError("forbidden", "Rejecting a lens needs “Data Lens: manage lenses”.")
        if row["status"] != "proposed":
            raise DataError("invalid", "Only a proposed lens can be rejected.")
    else:
        may_change(actor, row)
    if row["origin"] == "shipped":
        raise DataError("is_record", "A shipped lens is paused, not deleted.")
    out = lifecycle.soft_delete(conn, "lens", lens_id, version, lambda r: present(r, actor),
                                reason="rejected" if rejected else None)
    signals.close_for_lens(conn, lens_id, actor.id)
    return out


def restore(conn, actor: Actor, lens_id: str) -> dict:
    row = lifecycle.fetch(conn, "lens", lens_id, include_deleted=True)
    if row is None:
        raise DataError("not_found", "No such lens.")
    may_change(actor, row)
    row = lifecycle.restore(conn, "lens", lens_id)
    signals.reopen_for_lens(conn, lens_id, actor.id)
    return present(row, actor)


# -- subscriptions ----------------------------------------------------------------------------
def subscriptions(actor: Actor) -> list[dict]:
    if "lens" not in actor.parts:
        return []
    return [{"lens": r["lens_id"], "widget": r["widget"]} for r in all_rows(
        """SELECT s.lens_id, s.widget FROM di.lens_subscriptions s JOIN di.lens_lenses l ON l.id=s.lens_id
           WHERE s.person=:me AND l.deleted_at IS NULL ORDER BY s.created_at, s.lens_id""", {"me": actor.id})]


def subscribe(conn, actor: Actor, lens_id: str, widget: str) -> dict:
    live(conn, lens_id)
    if not figures.widget(actor, widget)["visible"]:
        raise DataError("out_of_scope", "That figure is outside your access.")
    made = conn.execute(text("""INSERT INTO di.lens_subscriptions(person,lens_id,widget) VALUES(:p,:l,:w)
                                ON CONFLICT DO NOTHING"""), {"p": actor.id, "l": lens_id, "w": widget}).rowcount
    if made:
        audit.record(conn, "lens.subscribed", "lens", lens_id, after={"widget": widget})
    return {"lens": lens_id, "widget": widget}


def unsubscribe(conn, actor: Actor, lens_id: str, widget: str) -> None:
    if conn.execute(text("DELETE FROM di.lens_subscriptions WHERE person=:p AND lens_id=:l AND widget=:w"),
                    {"p": actor.id, "l": lens_id, "w": widget}).rowcount:
        audit.record(conn, "lens.unsubscribed", "lens", lens_id, after={"widget": widget})


def subscribers(lens_id: str) -> list[str]:
    return [r["person"] for r in all_rows(
        "SELECT DISTINCT person FROM di.lens_subscriptions WHERE lens_id=:l", {"l": lens_id})]
