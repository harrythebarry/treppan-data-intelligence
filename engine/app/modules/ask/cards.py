"""The answer card and the spoken line. Every figure on a card is computed by code and written by code; the words of a
model answer come from `app.ai.explain`, which refuses a number that is not in the evidence.

The spoken line is built here from names and directions, never from a model's words, and holds no figure: it is heard
by whoever is in the room."""

from __future__ import annotations

import re
import secrets
import string
from collections.abc import Mapping, Sequence
from decimal import Decimal

from app.formatting import format_value
from app.modules.figures.domains import domain_of
from app.modules.figures.service import GROUP, present_load
from app.platform.outbox import has_figure
from app.semantic_model import measure_format

LABELS = {"certified": "Certified KPI", "composed": "Composed from catalogue measures",
          "exploratory": "Exploratory, not certified"}
ON_THE_CARD = "The answer is on the card."
ROWS = 12
# Number words a reader would hear as a figure. "One" and "first" are left: they are ordinary words.
NUMBER_WORDS = re.compile(
    r"\b(?:zero|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|\w+teen|twenty|thirty|forty|fifty|sixty|seventy|"
    r"eighty|ninety|hundreds?|thousands?|millions?|billions?|percent|per cent|half|halves|thirds?|quarters? of|doubled?|"
    r"tripled?|twice|dozens?)\b", re.I)


def new_id() -> str:
    """Letters only: what TAI and a link keep in place of the card holds no digit."""
    return "".join(secrets.choice(string.ascii_lowercase) for _ in range(26))


def holds_figure(words: str) -> bool:
    return has_figure(words) or bool(NUMBER_WORDS.search(words or ""))


def amount(value, measure: Mapping) -> str:
    """A figure as the finance screens write it: AED 1,234,567; 91.7%; 64 days."""
    if value is None:
        return "Not supplied"
    text = format_value(value, {"unit": measure.get("unit", "AED"), "format": measure_format(measure), "numeric": True})
    return f"{text} days" if measure.get("unit") == "days" else text


def moved(change, measure: Mapping) -> str:
    size = amount(abs(Decimal(str(change))), measure)
    return f"{size.removesuffix('%')} points" if measure.get("unit") == "%" else size


# -- spoken ---------------------------------------------------------------------------------------
def listed(names: Sequence[str]) -> str:
    """One, two and three."""
    return " and ".join([*([", ".join(names[:-1])] if len(names) > 1 else []), *names[-1:]])


def aloud(name: str) -> str | None:
    """A name that can be said without saying a figure, or None."""
    return None if holds_figure(name) else name


def spoken(label: str, place: str, route: str, figure: Mapping | None = None, kind: str = "figure",
           signed: bool = False, within: Sequence[str] = ()) -> str:
    """One or two short sentences: which figure, where, which way it went, and how it was reached. `within` names the
    companies "the group" means for a person who does not see all of them."""
    name, where = aloud(label), aloud(place)
    if kind == "definition":
        return f"The meaning of {name} is on the card." if name else ON_THE_CARD
    how = {"certified": "Certified by finance." if signed else "From the catalogue, not yet signed off by finance.",
           "composed": "Composed from catalogue measures.", "exploratory": "Exploratory, so check it first."}[route]
    if name is None:
        return f"{ON_THE_CARD} {how}"
    if place == GROUP and within:
        where = aloud(listed(within)) or "the companies you have access to"
    about = f"{name} for the group" if place == GROUP and not within else f"{name} for {where}" if where else name
    change = (figure or {}).get("change")
    if change is None:
        return f"{about} is on the card. {how}"
    way = "up on" if change > 0 else "down on" if change < 0 else "the same as"
    return f"{about}: {way} the {'last load' if 'load' in (figure.get('compareLabel') or '') else 'period before'}. {how}"


# -- cards --------------------------------------------------------------------------------------------
def signoff(state: Mapping) -> dict:
    return {"state": state["state"], "label": state["label"]}


def source(measure: Mapping) -> dict:
    return {"owner": measure["owner"], "definition": measure["definition"], "formula": measure["formula"]}


def figure_card(question: str, measure: Mapping, state: Mapping, fig: Mapping, say: str | None, *, kind: str = "figure",
                tracked: bool = False) -> dict:
    """A KPI's own figure, as `figures.figure` read it."""
    place, notes = fig["slice"], []
    change = fig.get("change")
    if change is not None:
        before = f"from {fig['compareLabel']}"
        notes.append(f"No change {before}." if change == 0
                     else f"{'Up' if change > 0 else 'Down'} {moved(change, measure)} {before}.")
    if kind == "why":
        notes.append("This is how it moved, not why.")
    when = fig.get("period") if measure["kind"] != "balance" else None
    covers = listed(fig.get("within") or [])
    notes.append(f"{'Covers ' + covers + ', which is what you have access to' if covers else 'Group' if place == GROUP else place}"
                 f"{', ' + when[:1].lower() + when[1:] if when else ''}, as of {fig_day(fig['asOf'])}.")
    if tracked:
        notes.append("You follow this figure through a task, so it is shown as it is now.")
    if state["state"] != "certified":
        notes.append(f"{state['label']}.")
    out = {"route": "certified", "label": LABELS["certified"], "question": question, "kind": kind,
           "title": measure["label"] if place == GROUP else f"{measure['label']}, {place}",
           "value": amount(fig["value"], measure), "note": " ".join(notes),
           "kpi": fig["kpi"], "slice": place, "domain": domain_of(fig["kpi"]),
           "figure": {k: fig.get(k) for k in ("value", "prev", "change", "compareLabel", "unit", "trend")},
           "period": fig.get("period"), "asOf": fig["asOf"], "load": fig["load"], "signoff": signoff(state),
           "source": source(measure),
           "spoken": spoken(say or measure["label"], place, "certified", fig, signed=state["state"] == "certified",
                            within=fig.get("within") or ())}
    if fig.get("within"):
        out["within"] = fig["within"]
    return out


def fig_day(day) -> str:
    return format_value(str(day), {"format": "date"})


def definition_card(question: str, measure: Mapping, state: Mapping, say: str | None, pub) -> dict:
    """What a KPI means. It reads no figure, so it needs no access to one."""
    return {"route": "certified", "label": "Definition from the catalogue", "question": question, "kind": "definition",
            "title": "What it means", "value": measure["label"],
            "note": f"{measure['definition']} {measure['formula']}.", "kpi": measure["id"],
            "domain": domain_of(measure["id"]), "load": present_load(pub), "signoff": signoff(state),
            "source": source(measure), "spoken": spoken(say or measure["label"], GROUP, "certified", kind="definition")}


def _cell(value, meta: Mapping, column: str) -> str:
    return format_value(value, meta.get(column) or {}, column)


def table_of(dataset: Mapping) -> dict | None:
    """The rows behind a composed or exploratory answer, written by code, cut to what a card holds."""
    meta = dataset.get("column_metadata") or {}
    columns = [c for c in dataset.get("columns") or [] if not c.endswith("_id")]
    if not columns or not dataset.get("rows"):
        return None
    rows = [[_cell(r.get(c), meta, c) for c in columns] for r in dataset["rows"][:ROWS]]
    return {"title": dataset.get("title"), "columns": [(meta.get(c) or {}).get("label") or c.replace("_", " ").capitalize()
                                                     for c in columns], "rows": rows,
            "total": len(dataset["rows"])}


def result_card(question: str, result: Mapping, pub) -> dict:
    """The engine's answer (app/workflows.run_analysis) as one card."""
    route, said = result.get("route") or "composed", result.get("narrative") or {}
    cards = result.get("cards") or []
    title = result.get("title") or said.get("headline") or "Answer"
    value = amount(cards[0]["value"], cards[0]) if len(cards) == 1 else ""
    words = [w for w in [said.get("headline"), *(said.get("paragraphs") or [])] if w]
    tables = [t for d in (result.get("datasets") or []) if (t := table_of(d))]
    out = {"route": route, "label": result.get("route_label") or LABELS[route], "question": question, "kind": "answer",
           "title": str(title)[:180], "value": value, "note": words[0] if words else "", "paragraphs": words[1:],
           "caveats": said.get("caveats") or [], "load": present_load(pub), "asOf": str(pub["as_of"])}
    if not (len(cards) == 1 and len(tables) <= 1 and len((tables or [{"rows": []}])[0]["rows"]) <= 1):
        out["tables"] = tables[:3]
    if result.get("signoff"):
        out["signoff"] = signoff(result["signoff"])
    if said.get("suggested_questions"):
        out["options"] = list(said["suggested_questions"])[:3]
    out["spoken"] = spoken(str(title), "", route)
    return out


# -- the reference TAI keeps ----------------------------------------------------------------------------
def reference(answer: Mapping) -> dict:
    """What an assistant stores in place of the card: enough to ask for it again, and no figure."""
    name = (answer.get("spoken") or ON_THE_CARD)
    title = answer["title"] if not holds_figure(answer["title"]) else "Answer from Data Intelligence"
    return {"type": "data.answer", "id": answer["id"], "title": title, "route": answer["route"], "spoken": name}


__all__ = ["LABELS", "ON_THE_CARD", "amount", "definition_card", "figure_card", "holds_figure",
           "new_id", "reference", "result_card", "spoken"]
