"""What people are told, and how often: at most five data items a person a day, across everything this engine sends
(signals, alerts, watched conversations, a digest), the gravest first, then what they can act on.

`tell(conn, person, items)` is the one way a module of this engine sends data news to a person. It takes what is left of
their five, writes one outbox event an item, and keeps the list for Home. Everything else stays in the app, untold."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date, datetime
from zoneinfo import ZoneInfo

from sqlalchemy import text

from app.platform import outbox

DAILY = 5
ZONE = ZoneInfo("Asia/Dubai")


def today() -> date:
    """The working day, where the people are. A test may replace it."""
    return datetime.now(ZONE).date()


@dataclass(frozen=True)
class Item:
    event_id: str           # stable: the same news is told once
    type: str               # signal.opened, alert.met, watch.found...
    object_type: str
    object_id: str
    text: str               # names and directions, no digit
    link: str
    severity: int           # 0 gravest
    can_act: bool = False
    tone: str = "amber"
    kind: str = "Signal"
    channels: tuple[str, ...] = ("app", "email")
    bundle: bool = True


def tell(conn, person: str, items: Iterable[Item], day: date | None = None) -> list[Item]:
    """Tell a person the gravest of these, within their five a day. Returns what was told."""
    day = day or today()
    conn.execute(text("SELECT pg_advisory_xact_lock(hashtext(:k))"), {"k": f"lens-told:{person}:{day}"})
    left = DAILY - conn.execute(text("SELECT count(*) FROM di.lens_told WHERE person=:p AND day=:d"),
                                {"p": person, "d": day}).scalar_one()
    told = []
    for item in sorted(items, key=lambda i: (i.severity, not i.can_act, i.event_id)):
        if len(told) >= left:
            break
        identifier = f"{item.event_id}:{person}"
        fresh = conn.execute(text("""INSERT INTO di.lens_told(event_id,person,day,kind,tone,severity,can_act,object_type,
                                        object_id,text,link) VALUES(:e,:p,:d,:k,:t,:s,:a,:ot,:oi,:x,:l)
                                     ON CONFLICT DO NOTHING"""),
                             {"e": identifier, "p": person, "d": day, "k": item.kind, "t": item.tone, "s": item.severity,
                              "a": item.can_act, "ot": item.object_type, "oi": item.object_id, "x": item.text,
                              "l": item.link}).rowcount
        if not fresh:
            continue
        outbox.emit(conn, item.type, [person], item.object_type, item.object_id, item.text, link=item.link,
                    channels=item.channels, bundle=item.bundle, id_=identifier)
        told.append(item)
    return told


def told_today(conn, person: str, day: date | None = None) -> list[Mapping]:
    return conn.execute(text("""SELECT * FROM di.lens_told WHERE person=:p AND day=:d
                                ORDER BY severity, NOT can_act, event_id"""),
                        {"p": person, "d": day or today()}).mappings().all()
