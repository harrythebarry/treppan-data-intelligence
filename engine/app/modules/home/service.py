"""Home (Today): the summary, the followed figures, what needs the person, and the daily bundle
(at most five items, ranked by severity and by whether the person can act).

Later modules add to Home through the registries here (`register_module`, `register_followed`,
`register_needs`, `register_daily`, `register_counts`); what ships answers from what exists now:
the load, the catalogue's sign-off states and tracked figures.
Words on Home carry no figure: titles name things and directions only.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping

from app.domain import model_for
from app.modules.access import service as access
from app.modules.figures import service as figures
from app.modules.figures.widgets import TRACKED_PREFIX
from app.platform.actor import Actor
from app.platform.errors import DataError
from app.platform.outbox import has_figure, without_figures
from app.semantic_model import measure_states

MODULES = ("boards", "lens", "rooms", "evidence")
EMPTY = {"boards": "Nothing followed yet", "lens": "No open signals", "rooms": "No open rooms",
         "evidence": "Nothing to review"}
HEADLINE_KPI = "FREE_CASH"
TONE_RANK = {"red": 0, "amber": 1, "purple": 2, "blue": 3, "gold": 4, "green": 5, "gray": 6}
DAILY_LIMIT = 5
FOLLOWED_LIMIT = 6

ModuleSource = Callable[[Actor], Mapping]
_modules: dict[str, ModuleSource] = {}
_followed: dict[str, Callable[[Actor], list[str]]] = {}
_needs: dict[str, Callable[[Actor], list[Mapping]]] = {}
_daily: dict[str, Callable[[Actor], list[Mapping]]] = {}
_counts: dict[str, Callable[[Actor], Mapping]] = {}


def register_module(module: str, source: ModuleSource) -> None:
    """(actor) -> {count, label, headline}: what waits in a module, for its Home card."""
    if module not in MODULES:
        raise ValueError(f"unknown module {module!r}")
    _modules[module] = source


def register_followed(name: str, source: Callable[[Actor], list[str]]) -> None:
    """(actor) -> widget ids the person follows, in order, already cut to what they see."""
    _followed[name] = source


def register_needs(name: str, source: Callable[[Actor], list[Mapping]]) -> None:
    """(actor) -> NeedsYouItem mappings {id, module, title, detail, due, urgent, to}."""
    _needs[name] = source


def register_daily(name: str, source: Callable[[Actor], list[Mapping]]) -> None:
    """(actor) -> DailyItem mappings {id, kind, tone, text, to} with `severity` (0 most
    severe) and `canAct` (bool) used for ranking."""
    _daily[name] = source


def register_counts(name: str, source: Callable[[Actor], Mapping]) -> None:
    """(actor) -> {"alerts": n, "watches": n}: added up across sources."""
    _counts[name] = source


def clean(words: str) -> str:
    """Home's words never carry a figure."""
    return without_figures(words) if has_figure(words) else words


def finance_view(measure_id: str, model) -> str:
    """The finance view that shows a KPI (after the overview, which shows a little of all)."""
    for view in sorted(model.dashboards.values(), key=lambda d: d["id"] == "overview"):
        for section in view["sections"]:
            shown = [t["measure"] for t in section.get("tiles", [])]
            shown += [m for c in section.get("charts", []) for m in c["measures"]]
            if measure_id in shown:
                return f"/data/finance/{view['id']}"
    return "/data/finance"


# -- summary -------------------------------------------------------------------------------
def summary(actor: Actor) -> dict:
    pub = figures.active_load()
    model = model_for(pub["semantic_version"])
    states = measure_states(pub)
    modules = {}
    for m in MODULES:
        source = _modules.get(m)
        found = dict(source(actor)) if source else {}
        count = int(found.get("count") or 0)
        modules[m] = {"count": count, "label": found.get("label") or (EMPTY[m] if not count else
                                                                      f"{count} waiting"),
                      "headline": clean(found.get("headline") or "")}
    counts = {"alerts": 0, "watches": 0}
    for source in list(_counts.values()):
        for k, v in (source(actor) or {}).items():
            if k in counts:
                counts[k] += int(v or 0)
    out = {"load": figures.present_load(pub),
           "certified": sum(1 for s in states.values() if s["state"] == "certified"),
           "underReview": sum(1 for s in states.values() if s["state"] == "under_review"),
           # Additive: neither signed off nor flagged; their definitions wait for finance.
           "awaiting": sum(1 for s in states.values()
                           if s["state"] not in ("certified", "under_review")),
           "modules": modules, **counts}
    if HEADLINE_KPI in model.measures and figures.sees(actor, HEADLINE_KPI, figures.GROUP):
        try:
            fig = figures.figure(actor, HEADLINE_KPI, figures.GROUP)
        except DataError:
            fig = None
        if fig and fig["value"] is not None:
            out["headline"] = {"kpi": HEADLINE_KPI, "value": fig["value"],
                               "change": fig.get("change") or 0, "unit": fig["unit"]}
    return out


# -- followed ------------------------------------------------------------------------------
def followed(actor: Actor) -> list[str]:
    """Tracked figures of the person's own tasks first, then what modules say they follow,
    then the group overview's headline figures they see; at most six, no repeats."""
    ids = [f"{TRACKED_PREFIX}{t['id']}" for t in access.tracked(actor)]
    for source in list(_followed.values()):
        ids.extend(source(actor) or [])
    if len(ids) < FOLLOWED_LIMIT:
        for w in figures.widgets(actor):
            if w["type"] == "kpi" and w.get("visible") and not w["id"].startswith(TRACKED_PREFIX) \
                    and str(w.get("source", "")) == "view:overview":
                ids.append(w["id"])
    return list(dict.fromkeys(ids))[:FOLLOWED_LIMIT]


# -- what needs the person -----------------------------------------------------------------
def review_items(actor: Actor) -> list[dict]:
    """KPIs under review on this load that the person signs off (certify) and sees."""
    if "certify" not in actor.parts:
        return []
    pub = figures.active_load()
    model = model_for(pub["semantic_version"])
    out = []
    for measure_id, state in measure_states(pub).items():
        if state["state"] != "under_review" or not figures.sees(actor, measure_id):
            continue
        out.append({"id": f"review-{measure_id}", "module": "boards",
                    "title": f"Explain or sign off {model.measures[measure_id]['label']}",
                    "detail": "A check on this load flagged it", "due": "Now",
                    "urgent": True, "to": finance_view(measure_id, model)})
    return out


def needs_you(actor: Actor) -> list[dict]:
    # A KPI's own name may hold a number ("Receivables over 90 days"): only words that come from
    # other modules are cleaned.
    items = review_items(actor)
    for source in list(_needs.values()):
        items.extend({**i, "title": clean(i["title"]), "detail": clean(i["detail"])}
                     for i in source(actor) or [])
    keys = ("id", "module", "title", "detail", "due", "urgent", "to")
    return [{k: i[k] for k in keys}
            for i in sorted(items, key=lambda i: (not i.get("urgent"), str(i.get("due") or "~")))]


# -- the daily bundle ----------------------------------------------------------------------
def review_daily(actor: Actor) -> list[dict]:
    pub = figures.active_load()
    model = model_for(pub["semantic_version"])
    out = []
    for measure_id, state in measure_states(pub).items():
        if state["state"] != "under_review" or not figures.sees(actor, measure_id):
            continue
        out.append({"id": f"daily-review-{measure_id}-{pub['id']}", "kind": "Under review",
                    "tone": "amber",
                    "text": f"{model.measures[measure_id]['label']} is under review on this load",
                    "to": finance_view(measure_id, model), "severity": 1,
                    "canAct": "certify" in actor.parts})
    return out


def daily(actor: Actor) -> list[dict]:
    """At most five, ranked by severity, then by whether the person can act, then tone."""
    items = review_daily(actor)
    for source in list(_daily.values()):
        items.extend({**i, "text": clean(i["text"])} for i in source(actor) or [])
    items.sort(key=lambda i: (int(i.get("severity", 3)), not i.get("canAct", False),
                              TONE_RANK.get(i.get("tone"), 9), str(i.get("id"))))
    return [{"id": i["id"], "kind": i["kind"], "tone": i["tone"], "text": i["text"],
             "to": i["to"]} for i in items[:DAILY_LIMIT]]
