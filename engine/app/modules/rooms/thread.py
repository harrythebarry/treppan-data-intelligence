"""The thread: messages, what they carry, and what each reader gets of them.

A message may carry words, an answer card, a figure (a snapshot or a live one) and evidence. Nothing a person sends is
believed: a figure is named by its KPI, place and load and read again for every reader; a card comes from the Ask module
by its id; evidence must be something its author can open.

Words that state a figure with nothing to check them against are held: their author sees them, others see only that a
message is held. Evidence releases them, or a check of the claim that reaches a verdict (checks.py).
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable, Mapping
from datetime import datetime, timedelta, timezone

from sqlalchemy import text

from app.modules.figures import service as figures
from app.platform import audit
from app.platform.actor import Actor
from app.platform.errors import DataError
from app.platform.lifecycle import RESTORE_DAYS
from app.platform.outbox import has_figure

from . import checks, gate
from .schemas import DataIn, EvidenceIn

HIDDEN_EVIDENCE = "Evidence outside your data access"
HIDDEN_CASE = "A case you cannot open"
NUMBER = re.compile(r"\d+(?:[.,]\d+)*")


def numbers(words: str | None) -> list[str]:
    """The figures a text states, in no order: "6 of 14" and "14 of 6" state the same."""
    return sorted(NUMBER.findall(words or ""))


def figure_title(pub, kpi: str, name: str) -> str:
    label = figures._model(pub).measures[kpi]["label"]
    return label if name == figures.GROUP else f"{label}, {name}"


# -- evidence ---------------------------------------------------------------------------------------
def case_for(actor: Actor, case_id: str) -> dict | None:
    """The Evidence case as this person may open it, or None."""
    try:
        from app.modules.evidence.service import case
    except ImportError:
        return None
    try:
        return case(actor, case_id)
    except DataError:
        return None


def card_for(actor: Actor, answer_id: str) -> dict:
    """The answer card of a question this person asked themselves, with what it rests on."""
    try:
        from app.modules.ask.service import card_for_room
    except ImportError as error:
        raise DataError("data_unavailable", "Answer cards cannot be posted here yet.") from error
    return card_for_room(actor, answer_id)


def settle_evidence(conn, actor: Actor, room: Mapping, items: Iterable[EvidenceIn]) -> tuple[list[dict], dict]:
    """(the evidence as kept, what it rests on). Each item must be something its author may open; the words for the
    room's own things are ours, not the browser's."""
    kept, pub = [], figures.active_load()
    for item in items:
        posted = conn.execute(text("SELECT * FROM di.rooms_messages WHERE id=:m AND room_id=:r AND deleted_at IS NULL"),
                              {"m": item.ref, "r": room["id"]}).mappings().first()
        out: dict = {"kind": item.kind, "ref": item.ref}
        if item.kind == "document":
            out |= {"label": item.label or item.ref, "reads": {}}
        elif item.kind == "case":
            if case_for(actor, item.ref) is None:
                raise DataError("not_found", "No such case, or it is outside your access.")
            out |= {"label": "An Evidence case", "reads": {}}
        elif item.kind == "answer":
            if posted is not None and posted["card"]:
                held = posted["card"]
            else:
                held = card_for(actor, item.ref)
            out |= {"label": f"Answer card: {held['card']['title']}", "reads": dict(held["reads"])}
        elif posted is not None and posted["data"] and item.kind == "figure":
            out |= {"label": f"Figure posted: {posted['data']['title']}", "reads": posted["data"]["reads"]}
        else:
            name, rows = gate.settle(actor, item.ref, item.slice or room["slice"], pub)
            measure = figures._model(pub).measures[item.ref]
            here = item.ref == room["kpi"] and name == room["slice"]
            views = [measure["view"]] if item.kind == "transactions" else []
            title = figure_title(pub, item.ref, name)
            out |= {"slice": name, "reads": gate.reads_of(item.ref, rows, views),
                    "label": f"Transactions behind {title}" if views else "The shared chart" if here else title}
        if not gate.covered(actor, out["reads"]):
            raise DataError("out_of_scope", "That evidence is outside your access.")
        if not any((e["kind"], e["ref"], e.get("slice")) == (out["kind"], out["ref"], out.get("slice")) for e in kept):
            kept.append(out)
    return kept, gate.merge(*(e["reads"] for e in kept))


def show_evidence(actor: Actor, items: Iterable[Mapping]) -> list[dict]:
    """Evidence as a reader may have it. What they could not open is counted by its place in the list, never named."""
    out = []
    for e in items:
        if not gate.covered(actor, e["reads"]):
            out.append({"kind": e["kind"], "ref": "", "label": HIDDEN_EVIDENCE, "hidden": True})
        elif e["kind"] == "case" and case_for(actor, e["ref"]) is None:
            out.append({"kind": "case", "ref": "", "label": HIDDEN_CASE, "hidden": True})
        else:
            out.append({k: e[k] for k in ("kind", "ref", "label", "slice") if e.get(k)})
    return out


def closed_case(shown: Iterable[Mapping]) -> bool:
    """Whether evidence as a reader has it includes a case they cannot open: what that case is about is not known here,
    so words that state a figure from it stay closed too."""
    return any(e["kind"] == "case" and e.get("hidden") for e in shown)


# -- a figure in a message ----------------------------------------------------------------------------
def attach(actor: Actor, data: DataIn) -> dict:
    """What is kept of a figure put in a message: which one, where, and the load it was posted on. No value."""
    if data.mode == "live" and not data.days:
        raise DataError("invalid", "Say for how many days it stays live.")
    pub = figures.active_load()
    widget = figures.widget(actor, data.widget)
    asked = data.slice or (widget.get("request") or {}).get("slice") or figures.GROUP
    name, rows = gate.settle(actor, widget["kpi"], asked, pub)
    figures.figure(actor, widget["kpi"], name)      # refused here when it cannot be cut to the place
    out = {"widget": widget["id"], "kpi": widget["kpi"], "slice": name, "title": figure_title(pub, widget["kpi"], name),
           "mode": data.mode, "load": str(pub["id"]), "reads": gate.reads_of(widget["kpi"], rows)}
    if data.mode == "live":
        out |= {"days": data.days, "until": (datetime.now(timezone.utc) + timedelta(days=data.days)).isoformat()}
    return out


def show_data(actor: Actor, data: Mapping, memo: dict) -> dict:
    """A posted figure as a reader sees it now: read again on the load it stands on, with their own access."""
    over = data["mode"] == "live" and datetime.fromisoformat(data["until"]) <= datetime.now(timezone.utc)
    out = {k: data[k] for k in ("widget", "kpi", "slice", "title", "mode", "days", "until") if k in data}
    out["status"] = "snapshot" if data["mode"] == "snapshot" else "expired" if over else "live"
    load = data["load"] if data["mode"] == "snapshot" else data.get("last_load") if over else None
    try:
        out["load"] = figures.present_load(figures.active_load(data["load"]))
    except DataError:
        out["load"] = {"id": data["load"], "at": data.get("until", ""), "label": "an earlier load", "stale": True}
    if not gate.covered(actor, data["reads"]):
        return {"title": "A figure outside your data access", "widget": "", "kpi": "", "slice": "", "mode": data["mode"],
                "status": out["status"], "load": out["load"]}
    key = (data["kpi"], data["slice"], load)
    if key not in memo:
        try:
            memo[key] = figures.figure(actor, data["kpi"], data["slice"], load=load)
        except DataError:
            memo[key] = None
    if found := memo[key]:
        out["values"] = {k: found[k] for k in ("unit", "value", "prev", "trend", "target", "load", "change", "compareLabel")
                         if k in found}
    return out


def freeze_expired() -> int:
    """A live figure that has run its days stays on the load that was active then. Run on the clock."""
    from app.db import engine

    with engine().begin() as conn:
        return conn.execute(text("""UPDATE di.rooms_messages
            SET data = data || jsonb_build_object('last_load', CAST(:load AS text))
            WHERE data->>'mode'='live' AND NOT data ? 'last_load' AND CAST(data->>'until' AS timestamptz) <= now()"""),
                            {"load": str(figures.active_load()["id"])}).rowcount


# -- reading ------------------------------------------------------------------------------------------
def rests_on(m: Mapping) -> dict:
    return gate.merge((m["card"] or {}).get("reads"), (m["data"] or {}).get("reads"), m["reads"],
                      *(e["reads"] for e in m["evidence"]))


def has_words_for(actor: Actor, m: Mapping, closed_case: bool) -> bool:
    """Whether this person gets the words of a message in a room they may open. `show` and `service.may_read` both ask
    here. `closed_case`: an Evidence case among its evidence is one they cannot open, or nobody asked."""
    if m["deleted_at"] or not m["text"]:
        return False
    if m["author"] == actor.id:
        return True                 # their own words are theirs
    if m["held"]:
        return False
    # Anybody else's figure needs the access it rests on.
    return not has_figure(m["text"]) or (not closed_case and gate.covered(actor, rests_on(m)))


def show(actor: Actor, m: Mapping, check: Mapping | None = None, memo: dict | None = None) -> dict:
    """One message as this reader may have it."""
    mine = m["author"] == actor.id
    out = {"id": m["id"], "room": m["room_id"], "author": m["author"], "at": m["at"], "evidence": []}
    if m["deleted_at"]:
        return out | {"deletedAt": m["deleted_at"]}
    if m["edited_at"]:
        out["editedAt"] = m["edited_at"]
    if m["held"]:
        out["held"] = True
        if not mine:
            return out
    out["evidence"] = show_evidence(actor, m["evidence"])
    if has_words_for(actor, m, closed_case(out["evidence"])):
        out["text"] = m["text"]
    elif m["text"]:
        out["textHidden"] = True
    if m["card"]:
        if gate.covered(actor, m["card"]["reads"]):
            out["card"] = m["card"]["card"]
        else:
            out["cardHidden"] = True
    if m["data"]:
        out["data"] = show_data(actor, m["data"], {} if memo is None else memo)
    # For somebody who may not open the case made from this message there is no such case, so nothing hints at one.
    if m["claim"] and case_for(actor, m["claim"]) is not None:
        out["claim"] = m["claim"]
    if check is not None and (shown := checks.show(actor, check, mine)):
        out["check"] = shown
    return out


def page(conn, actor: Actor, room_id: str, after: int, limit: int) -> list[dict]:
    gate.room(conn, actor, room_id)
    return [dict(r) for r in conn.execute(text("""SELECT * FROM di.rooms_messages WHERE room_id=:r AND n>:n
                                                  ORDER BY n LIMIT :l"""),
                                          {"r": room_id, "n": after, "l": limit + 1}).mappings()]


def show_all(actor: Actor, rows: list[Mapping]) -> list[dict]:
    memo: dict = {}
    latest = checks.latest([r["id"] for r in rows])
    return [show(actor, r, latest.get(r["id"]), memo) for r in rows]


def one(conn, actor: Actor, message_id: str) -> dict:
    row = conn.execute(text("SELECT * FROM di.rooms_messages WHERE id=:m"), {"m": message_id}).mappings().one()
    return show(actor, row, checks.latest([message_id], conn).get(message_id))


# -- writing ------------------------------------------------------------------------------------------
def own(conn, actor: Actor, room_id: str, message_id: str, act: str, deleted: bool = False, read: bool = False
        ) -> tuple[dict, dict]:
    """(the room, the message) for the message's author: both locked and the room open, or neither when only reading."""
    room = gate.room(conn, actor, room_id, lock=not read, change=not read)
    found = conn.execute(text("SELECT * FROM di.rooms_messages WHERE id=:m AND room_id=:r"
                              + ("" if read else " FOR UPDATE")),
                         {"m": message_id, "r": room_id}).mappings().first()
    if found is None or (found["deleted_at"] is not None) != deleted:
        raise DataError("not_found", "No such message.")
    if found["author"] != actor.id:
        raise DataError("not_owner", f"Only its author can {act}.")
    return room, dict(found)


def post(conn, actor: Actor, room_id: str, body) -> dict:
    room = gate.room(conn, actor, room_id, lock=True, change=True)
    if not body.text and not body.data and not body.answer:
        raise DataError("invalid", "Write a message.")
    evidence, _ = settle_evidence(conn, actor, room, body.evidence)
    data = attach(actor, body.data) if body.data else None
    card = None
    if body.answer:
        found = card_for(actor, body.answer)
        if not gate.covered(actor, found["reads"]):
            raise DataError("out_of_scope", "That answer is outside your access.")
        shape = {k: found["card"][k] for k in ("route", "title", "value", "note", "widget") if found["card"].get(k) is not None}
        card = {"card": shape, "reads": dict(found["reads"]), "answer": body.answer}
    held = has_figure(body.text or "") and not (evidence or data or card)
    message = conn.execute(text("""INSERT INTO di.rooms_messages(room_id,author,text,evidence,card,data,held,shown_at)
            VALUES(:r,:a,:t,CAST(:e AS jsonb),CAST(:c AS jsonb),CAST(:d AS jsonb),:h,CASE WHEN :h THEN NULL ELSE now() END)
            RETURNING id"""),
                           {"r": room_id, "a": actor.id, "t": body.text or None, "e": json.dumps(evidence),
                            "c": json.dumps(card) if card else None, "d": json.dumps(data) if data else None,
                            "h": held}).scalar_one()
    gate.touch(conn, room_id, **({"state": "discussing"} if room["state"] == "opened" else {}))
    audit.record(conn, "message.posted", "message", message, after={"room": room_id, "held": held})
    return one(conn, actor, message)


def release(conn, message_id: str, reads: Mapping | None = None) -> None:
    """A held message has something to be checked against now: the others see it, and it is new to them."""
    conn.execute(text("""UPDATE di.rooms_messages SET held=false, shown_at=COALESCE(shown_at, now()),
                           reads=CAST(:d AS jsonb) WHERE id=:m"""), {"m": message_id, "d": json.dumps(dict(reads or {}))})


def edit(conn, actor: Actor, room_id: str, message_id: str, words: str) -> dict:
    _, m = own(conn, actor, room_id, message_id, "edit a message")
    if not words and not m["card"] and not m["data"]:
        raise DataError("invalid", "A message cannot be empty: delete it instead.")
    carries = bool(m["card"] or m["data"])
    new = numbers(words) != numbers(m["text"])
    # Evidence and a check were for what it stated then. New figures wait for their own, and so does a statement that
    # only a check had released, once its words change.
    checked_only = not m["evidence"] and words != m["text"]
    held = has_figure(words) and not carries and (new or m["held"] or checked_only)
    conn.execute(text("""UPDATE di.rooms_messages SET text=:t, edited_at=now(), held=:h,
                           shown_at=CASE WHEN :h THEN NULL ELSE COALESCE(shown_at, now()) END,
                           claim=CASE WHEN :n THEN NULL ELSE claim END,
                           reads=CASE WHEN :n THEN '{}'::jsonb ELSE reads END WHERE id=:m"""),
                 {"t": words or None, "h": held, "n": new, "m": message_id})
    if words != m["text"]:
        checks.drop(conn, message_id)
    gate.touch(conn, room_id)
    audit.record(conn, "message.edited", "message", message_id, after={"room": room_id, "held": held})
    return one(conn, actor, message_id)


def rested_on(conn, room_id: str, message_id: str) -> None:
    """A message a decision rests on is not taken away from under it."""
    found = conn.execute(text("""SELECT bool_or(recorded_at IS NOT NULL) FROM di.rooms_decisions WHERE room_id=:r
                                   AND withdrawn_at IS NULL AND evidence @> CAST(:e AS jsonb)"""),
                         {"r": room_id, "e": json.dumps([{"ref": message_id}])}).scalar()
    if found is not None:
        raise DataError("is_record" if found else "has_decision",
                        "A recorded decision rests on this message: it is kept." if found else
                        "The proposed decision rests on this message. Withdraw the decision first.")


def delete(conn, actor: Actor, room_id: str, message_id: str) -> dict:
    own(conn, actor, room_id, message_id, "delete a message")
    rested_on(conn, room_id, message_id)
    at = conn.execute(text("""UPDATE di.rooms_messages SET deleted_at=now(), deleted_by=:a WHERE id=:m
                              RETURNING deleted_at"""), {"a": actor.id, "m": message_id}).scalar_one()
    gate.touch(conn, room_id)
    audit.record(conn, "message.deleted", "message", message_id, after={"room": room_id})
    return {"type": "message", "id": message_id, "restoreUntil": at + timedelta(days=RESTORE_DAYS)}


def restore(conn, actor: Actor, room_id: str, message_id: str) -> dict:
    _, m = own(conn, actor, room_id, message_id, "restore a message", deleted=True)
    if m["cleared_at"] or m["deleted_at"] < datetime.now(timezone.utc) - timedelta(days=RESTORE_DAYS):
        raise DataError("not_found", "Its 30 days have passed.")
    conn.execute(text("UPDATE di.rooms_messages SET deleted_at=NULL, deleted_by=NULL WHERE id=:m"), {"m": message_id})
    gate.touch(conn, room_id)
    audit.record(conn, "message.restored", "message", message_id, after={"room": room_id})
    return one(conn, actor, message_id)


def add_evidence(conn, actor: Actor, room_id: str, message_id: str, items: list[EvidenceIn]) -> dict:
    room, m = own(conn, actor, room_id, message_id, "attach evidence to a message")
    if not items:
        raise DataError("needs_evidence")
    fresh, _ = settle_evidence(conn, actor, room, items)
    have = {(e["kind"], e["ref"], e.get("slice")) for e in m["evidence"]}
    evidence = [*m["evidence"], *(e for e in fresh if (e["kind"], e["ref"], e.get("slice")) not in have)]
    conn.execute(text("UPDATE di.rooms_messages SET evidence=CAST(:e AS jsonb) WHERE id=:m"),
                 {"e": json.dumps(evidence), "m": message_id})
    release(conn, message_id, m["reads"])
    gate.touch(conn, room_id)
    audit.record(conn, "message.evidence_attached", "message", message_id,
                 after={"room": room_id, "kinds": [e["kind"] for e in fresh]})
    return one(conn, actor, message_id)


def clear_deleted() -> int:
    """Thirty days after it was deleted a message's words are gone for good; its place in the thread stays."""
    from app.db import engine

    with engine().begin() as conn:
        conn.execute(text("""DELETE FROM di.rooms_checks WHERE message_id IN (SELECT id FROM di.rooms_messages
                               WHERE deleted_at <= now() - make_interval(days => :d) AND cleared_at IS NULL)"""),
                     {"d": RESTORE_DAYS})
        return conn.execute(text("""UPDATE di.rooms_messages SET text=NULL, card=NULL, data=NULL, evidence='[]', reads='{}',
                                      cleared_at=now() WHERE deleted_at <= now() - make_interval(days => :d)
                                      AND cleared_at IS NULL"""), {"d": RESTORE_DAYS}).rowcount




def check(conn, actor: Actor, room_id: str, message_id: str) -> dict:
    """Its author has the message's statement checked against the data. The router queues the work after the commit."""
    _, m = own(conn, actor, room_id, message_id, "check the claim of a message")
    if not m["text"]:
        raise DataError("invalid", "Only a written statement can be checked.")
    checks.ask(conn, actor, m)
    gate.touch(conn, room_id)
    return one(conn, actor, message_id)
