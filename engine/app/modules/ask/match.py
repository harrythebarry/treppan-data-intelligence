"""Which KPI a question names, where and for when. Code only: no model, and no figure is read here.

Every word has to be accounted for. A question is matched when what is left after taking out the place, the period, the
KPI's own words and plain filler is nothing; otherwise it is refused with the word that stopped it. A wrong figure with a
Certified label is worse than a question sent back, so a doubt is always a refusal.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date
from functools import lru_cache
from pathlib import Path

import yaml

from app.semantic_model import MONTH_NAMES, calendar_range, is_period, resolve_period

WORDS = Path(__file__).with_name("words.yaml")
NUMBERS = {"thirteen": "13", "twelve": "12", "thirty": "30", "ninety": "90"}
PRESETS = [
    (r"(?:so far )?this month|current month|month to date|mtd", "this_month"),
    (r"(?:last|previous|prior) month", "last_month"),
    (r"(?:so far )?this quarter|current quarter|quarter to date|qtd", "this_quarter"),
    (r"(?:last|previous|prior) quarter", "last_quarter"),
    (r"year to date|ytd|(?:so far )?this year|current year", "year_to_date"),
    (r"(?:(?:over|in|for) )?(?:the )?(?:last|past) 12 months", "last_12_months"),
    (r"(?:(?:over|in|for) )?(?:the )?next 13 weeks", "next_13_weeks"),
]
MONTHS = "|".join(m.lower() for m in MONTH_NAMES)
SINCE_LOAD = re.compile(r"\bsince (?:the )?(?:last|previous) (?:load|refresh|update)\b|\b(?:on|from) the (?:last|previous) load\b")
AT_END = re.compile(r"\b(?:(?:at|by|as at|as of) )?(?:the )?(?:end|close) (?=of )")
DEFINE = re.compile(r"\b(?:what does (?P<a>.+?) mean|(?:define|definition of|meaning of|what is meant by|explain the term) (?P<b>.+)"
                    r"|how (?:is|are) (?P<c>.+?) (?:calculated|worked out|defined|computed))(?: |$)")
MOVED = {"rise", "rose", "risen", "rising", "up", "increase", "increased", "fall", "fell", "fallen", "falling", "down",
         "drop", "dropped", "decrease", "decreased", "change", "changed", "move", "moved", "went", "gone", "go"}
WHY = {"why", "cause", "caused", "reason", "because"}


def fold(words: str) -> str:
    """Lower case, without accents, possessives or punctuation; small number words as digits."""
    plain = unicodedata.normalize("NFKD", words or "").encode("ascii", "ignore").decode().lower()
    plain = re.sub(r"['`](?:s|re|ve|d|ll|m)\b", "", plain.replace("’", "'"))
    plain = re.sub(r"[^a-z0-9%]+", " ", plain.replace("%", " % "))
    return " ".join(NUMBERS.get(w, w) for w in plain.split())


def stem(word: str) -> str:
    """One form for singular and plural. Nothing cleverer: 'owed' and 'owe' are different questions."""
    if len(word) > 4 and word.endswith("ies"):
        return word[:-3] + "y"
    return word[:-1] if len(word) > 3 and word.endswith("s") and not word.endswith(("ss", "us")) else word


def tokens(words: str) -> list[str]:
    return [stem(w) for w in fold(words).split()]


@dataclass(frozen=True)
class Named:
    """The words of one KPI."""
    ask: str
    say: tuple[frozenset[str], ...]
    known: frozenset[str]
    spoken: str | None


@dataclass(frozen=True)
class Found:
    kpi: str
    slice: str = "Group"
    period: str | None = None
    kind: str = "figure"                # figure | change | why | definition


@dataclass(frozen=True)
class Missed:
    """Why code cannot answer. `near`: the KPIs its words come closest to."""
    reason: str                         # unknown | breakdown | several | place | time | nothing | definition
    words: tuple[str, ...] = ()
    near: tuple[str, ...] = field(default=())


@lru_cache(maxsize=1)
def vocabulary() -> tuple[dict, frozenset[str], frozenset[str]]:
    raw = yaml.safe_load(WORDS.read_text(encoding="utf-8"))
    return (raw["kpis"], frozenset(stem(w) for w in fold(raw["filler"]).split()),
            frozenset(stem(w) for w in fold(raw["breakdown"]).split()))


def names(measures) -> dict[str, Named]:
    """The words of every KPI that has one value, from this module's file and the catalogue's labels."""
    table, _, _ = vocabulary()
    out = {}
    for id_, m in measures.items():
        if m["kind"] == "series":
            continue
        row = table.get(id_, {})
        label = frozenset(tokens(m["label"]))
        say = tuple({label - {"to", "of", "in", "by"}, *(frozenset(tokens(str(p))) for p in row.get("say", []))})
        known = label.union(*say, (stem(str(w)) for w in row.get("also", [])))
        out[id_] = Named(row.get("ask") or f"What is {m['label']}?", say, known, row.get("spoken"))
    return out


# -- when ---------------------------------------------------------------------------------------
def take_period(words: str, as_of: date) -> tuple[str, list[str]]:
    """The question without its periods, and the periods: presets, or 2026, 2026-Q3, 2026-10."""
    found: list[str] = []

    def keep(value):
        def swap(match):
            found.append(value(match) if callable(value) else value)
            return " | "
        return swap

    def latest(period_in):
        """A month or quarter named without its year is the latest one that has begun."""
        this = period_in(as_of.year)
        return this if calendar_range(this)[0] <= as_of else period_in(as_of.year - 1)

    for pattern, preset in PRESETS:
        words = re.sub(rf"\b(?:{pattern})\b", keep(preset), words)
    words = re.sub(r"\bq([1-4]) (20\d\d)\b", keep(lambda m: f"{m[2]}-Q{m[1]}"), words)
    words = re.sub(r"\b(20\d\d) q([1-4])\b", keep(lambda m: f"{m[1]}-Q{m[2]}"), words)
    words = re.sub(r"\bq([1-4])\b", keep(lambda m: latest(lambda y: f"{y}-Q{m[1]}")), words)

    def month(name):
        return f"{[x.lower() for x in MONTH_NAMES].index(name) + 1:02d}"

    words = re.sub(rf"\b({MONTHS}) (20\d\d)\b", keep(lambda m: f"{m[2]}-{month(m[1])}"), words)
    # "may" is also a verb, so a month on its own needs its preposition.
    words = re.sub(rf"\b(?:in|for|during|of) ({MONTHS})\b(?! \d)",
                   keep(lambda m: latest(lambda y: f"{y}-{month(m[1])}")), words)
    words = re.sub(r"\blast year\b", keep(str(as_of.year - 1)), words)
    words = re.sub(r"\b(20\d\d)\b", keep(lambda m: m[1]), words)
    return words, found


# -- where --------------------------------------------------------------------------------------
def take_places(words: str, places: list[str]) -> tuple[str, list[str]]:
    """The question without the names of companies and projects, and those names, longest first."""
    found = []
    for place in sorted(places, key=lambda p: -len(p)):
        pattern = rf"\b{re.escape(fold(place))}\b"
        if re.search(pattern, words):
            found.append(place)
            words = re.sub(pattern, " | ", words)
    return words, found


# -- what --------------------------------------------------------------------------------------------
def named(asked: set[str], table: dict[str, Named]) -> list[str]:
    """The KPIs whose longest set of words the question holds; more than one is a tie."""
    best, out = 0, []
    for id_, n in table.items():
        size = max((len(s) for s in n.say if s <= asked), default=0)
        if size > best:
            best, out = size, [id_]
        elif size and size == best:
            out.append(id_)
    return out


def near(asked: set[str], table: dict[str, Named], limit: int = 3) -> tuple[str, ...]:
    _, filler, _ = vocabulary()
    asked = asked - filler
    scored = [(max(len(s & asked) / len(s) for s in n.say), i) for i, (id_, n) in enumerate(table.items())
              if asked & n.known]
    ids = list(table)
    return tuple(ids[i] for _, i in sorted(scored, key=lambda x: (-x[0], x[1]))[:limit])


def definition(question: str, measures) -> Found | Missed | None:
    """"What does days sales outstanding mean?" reads no figure, so the place and the period do not matter."""
    found = DEFINE.search(fold(question))
    if not found:
        return None
    table = names(measures)
    asked = set(tokens(next(g for g in found.groups() if g)))
    ids = named(asked, table)
    _, filler, _ = vocabulary()
    if len(ids) != 1 or asked - table[ids[0]].known - filler:
        return Missed("definition", near=near(asked, table))
    return Found(ids[0], kind="definition")


def match(question: str, measures, places: list[str], as_of: date, about: Found | None = None) -> Found | Missed:
    """`measures`: the catalogue's. `places`: every company, entity and project name. `about`: what the page shows,
    used for whatever the question leaves out; its `kpi` is empty when the page is about a place and not a figure."""
    meaning = definition(question, measures)
    if meaning is not None:
        return meaning
    table = names(measures)
    _, filler, breakdown = vocabulary()
    words = fold(question)
    words, since_load = SINCE_LOAD.subn(" | ", words)
    words, at_end = AT_END.subn("", words)
    words, periods = take_period(words, as_of)
    words, where = take_places(words, places)
    said = [stem(w) for w in words.split() if w != "|"]
    asked = set(said)
    moved, why = asked & {stem(w) for w in MOVED}, bool(asked & WHY)
    if len(where) > 1 or len(set(periods)) > 1:
        return Missed("several", near=near(asked, table))
    ids = named(asked, table)
    if len(ids) > 1:
        return Missed("several", near=tuple(ids[:4]))
    if not ids and (about is None or not about.kpi):
        rest = tuple(w for w in said if w not in filler and w not in moved and w not in WHY)
        return Missed("breakdown" if asked & breakdown else "nothing", rest, near(asked, table))
    if ids:
        kpi, known = ids[0], table[ids[0]].known
        elsewhere = about is None or (bool(about.kpi) and about.kpi != kpi)
    else:
        kpi, known, elsewhere = about.kpi, frozenset(), False
    rest = [w for w in said if w not in known and w not in filler
            and not (w in moved or w in WHY)]
    if rest:
        kind = "breakdown" if set(rest) & breakdown else "unknown"
        return Missed(kind, tuple(dict.fromkeys(rest)), near(asked, table) or (kpi,))
    measure = measures[kpi]
    if re.search(r"\bhow many\b", fold(question)) and measure.get("unit", "AED") in ("AED", "%"):
        return Missed("unknown", ("many",), (kpi,))          # they asked for a count, and this is an amount
    if since_load and measure["kind"] != "balance":
        return Missed("time", near=(kpi,))                   # a flow is compared with the period before it
    if at_end and not (periods and measure["kind"] == "balance" and _over(periods[0], as_of)):
        return Missed("time", near=(kpi,))                   # only a balance stands at an end, and only at one that is past
    slice_ = where[0] if where else "Group" if "group" in asked else about.slice if about else "Group"
    if periods:
        period = fitting(measure, periods[0], as_of)
        if isinstance(period, Missed):
            return Missed("time", near=(kpi,))
    else:
        # The page's period, where this figure can be read for it: nobody asked for it in so many words.
        period = fitting(measure, None if elsewhere else about.period, as_of)
        period = fitting(measure, None, as_of) if isinstance(period, Missed) else period
    return Found(kpi, slice_, period, "why" if why else "change" if moved or since_load else "figure")


def _over(period: str, as_of: date) -> bool:
    """Whether this period has ended by the load date."""
    end = resolve_period(period, as_of)[1]
    return end is not None and end < as_of


def fitting(measure, period: str | None, as_of: date) -> str | None | Missed:
    """The period to read a KPI for, or Missed when it has no value for the one asked. A balance stands at the load
    date, so only cash, which keeps its month ends, can be read at an earlier one."""
    if measure["kind"] == "projection":
        return "next_13_weeks" if period in (None, "next_13_weeks") else Missed("time")
    if period is None:
        return None
    if period == "next_13_weeks" or not is_period(period):
        return Missed("time")
    start, end = resolve_period(period, as_of)
    if start and start > as_of:
        return Missed("time")
    if measure["kind"] == "balance":
        if end is None or end >= as_of:
            return None
        return period if measure.get("month_end") else Missed("time")
    return period
