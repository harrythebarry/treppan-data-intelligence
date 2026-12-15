"""Data lenses: standing objectives that watch every load. See docs/DATA_LENSES.md.

A lens is a YAML file in context/lenses/, published with the semantic model. On every
activated load a `lens_run` job evaluates each of its checks at every layer of the
organisation, locates each finding at the deepest layer that explains it, and carries the
findings from one load to the next: opened, seen, escalated, resolved, dismissed, reopened.

Code detects, measures and decides. The model only narrates the findings that surface, under
the same digits rule as every answer, and a lens run succeeds without it.

Every figure is read with the organisation's full access, as task verification does. Access
is applied when findings are read (`visible`), never when they are computed.
"""

import hashlib
import json
import logging
import re
import string
from dataclasses import dataclass
from datetime import date, timedelta
from functools import lru_cache
from uuid import uuid4

from sqlalchemy import text

from app.claims import Evaluator, num
from app.db import (
    all_rows,
    analytics_connection,
    engine,
    json_param,
    json_safe,
    one,
    previous_publication,
)
from app.domain import model_for
from app.errors import ServiceError
from app.formatting import format_value
from app.lens_detectors import (
    CHANGE_RULES,
    COMPARISONS,
    MIX_RULES,
    SEVERITIES,
    ExpressionError,
    band_condition,
    change,
    evaluate,
    mix,
    names_in,
    restated,
    threshold,
)
from app.semantic_model import (
    SIGNOFF_LABELS,
    MetricRequest,
    drill,
    measure_states,
    range_label,
    resolve_period,
    run_request,
)

logger = logging.getLogger(__name__)

FULL_ACCESS = {"allowed_businesses": "*", "allowed_projects": "*"}
JOB_KIND = "lens_run"
POLARITIES = ("risk", "opportunity", "trust")
DETECTORS = ("threshold", "change", "mix", "restatement")
EXPLANATIONS = ("breakdown", "decompose")
# Weakest first: a signal carries the weakest state among the measures it uses.
TRUST_ORDER = ("under_review", "projection", "draft", "reconciled", "certified")
TRUST_WEIGHT = {"under_review": 0.5, "projection": 0.8, "draft": 0.8, "reconciled": 1.0,
                "certified": 1.0}
SEVERITY_RANK = {s: i for i, s in enumerate(SEVERITIES)}
NOVELTY = {"new": 1.0, "escalated": 1.2, "persisting": 0.7}
LOCATE_SHARE = 0.6     # fired children carrying this share of a parent replace it
REOPEN_FACTOR = 1.5    # a dismissed finding reopens when it grows past this multiple
HEADLINE_FIELDS = {"slice", "value", "threshold", "window", "impact", "previous", "delta",
                   "measure", "previous_load"}
SPECIAL_NAMES = {"value", "previous", "threshold"}
FIGURE_UNITS = {"AED", "%", "x", "days", "number"}
DISMISS_REASONS = ("expected", "seasonal", "known_event", "definition_issue", "not_material",
                   "other")


# ---------------------------------------------------------------- definitions

def lenses_of(model):
    return {lens["id"]: lens for lens in model.data.get("lenses", [])}


def lens_version(lens):
    return hashlib.sha256(json.dumps(lens, sort_keys=True, default=str).encode()).hexdigest()[:16]


def organisation(model):
    for hierarchy in model.hierarchies:
        if hierarchy["id"] == "organisation":
            return list(hierarchy["levels"])
    return ["business", "entity", "project"]


def normal_figure(definition):
    if isinstance(definition, str):
        return {"expr": definition, "unit": "AED"}
    return dict(definition)


def lens_figures(model, lens):
    """The lens's named figures, with those of the lens it reuses underneath."""
    figures = {}
    used = lens.get("use_figures")
    if used:
        figures.update(lenses_of(model)[used].get("figures") or {})
    figures.update(lens.get("figures") or {})
    return {name: normal_figure(d) for name, d in figures.items()}


def is_measure(model, value):
    return isinstance(value, str) and value in model.measures


def check_plan(model, lens, check):
    """The figures one check needs, its main figure, its impact expression and value unit."""
    figures = lens_figures(model, lens)
    window = "check" if "window" in check else "as_of"
    detector = check["detector"]
    main = check.get("figure")
    if detector == "mix":
        figures["_part"] = {"measure": check["measure"], "window": window}
        figures["_whole"] = {"measure": check["of"], "window": window}
        main = "_part"
    elif "measure" in check:
        figures["_value"] = {"measure": check["measure"], "window": window}
        main = "_value"
    impact = check.get("impact")
    if is_measure(model, impact):
        figures["_impact"] = {"measure": impact, "window": window}
        impact = "_impact"
    expressions = [impact] + [b.get("impact") for b in check.get("bands", [])]
    roots = {main} | {n for e in expressions if e for n in names_in(e)} - SPECIAL_NAMES
    if detector == "mix":
        roots |= {"_whole"}
    order = dependency_order(figures, roots)
    unit = "%" if detector == "mix" else figure_unit(model, figures[main])
    return {"figures": figures, "order": order, "main": main, "impact": impact, "unit": unit}


def dependency_order(figures, roots):
    """Figure names in an order where every input comes before the figures that use it."""
    order, visiting = [], set()

    def visit(name):
        if name in order:
            return
        if name in visiting:
            raise ValueError(f"figure {name} refers to itself")
        if name not in figures:
            raise ValueError(f"unknown figure {name}")
        visiting.add(name)
        if "expr" in figures[name]:
            for inner in sorted(names_in(figures[name]["expr"])):
                visit(inner)
        visiting.discard(name)
        order.append(name)

    for root in sorted(roots):
        visit(root)
    return order


def figure_unit(model, figure):
    if "measure" in figure:
        return model.measure_unit(figure["measure"])
    return figure.get("unit", "AED")


def figure_label(model, name, figure):
    if figure.get("label"):
        return figure["label"]
    if "measure" in figure:
        return model.measures[figure["measure"]]["label"]
    return name.replace("_", " ").capitalize()


def check_measures(model, lens, check):
    if check["detector"] == "restatement":
        measures = list(check["measures"])
    else:
        plan = check_plan(model, lens, check)
        measures = [plan["figures"][n]["measure"] for n in plan["order"]
                    if "measure" in plan["figures"][n]]
    return list(dict.fromkeys(measures + list(lens.get("trust_from") or [])))


# ---------------------------------------------------------------- validation

def window_problem(model, measure_id, window):
    """Why a window does not fit a measure, or None."""
    kind = model.measures[measure_id]["kind"]
    if window == "as_of":
        return None if kind == "balance" else f"{measure_id} is a {kind}; as_of fits a balance"
    if not isinstance(window, dict) or len(window) != 1:
        return f"window {window!r} for {measure_id} is not one of the window forms"
    (form, value), = window.items()
    if form in ("due_through_days", "due_between_days"):
        if kind != "projection":
            return f"{form} fits a projection; {measure_id} is a {kind}"
        values = value if isinstance(value, list) else [value]
        if form == "due_between_days" and (len(values) != 2 or values[0] > values[1]):
            return f"due_between_days needs [from, to] for {measure_id}"
        return None if all(isinstance(v, int) and v >= 0 for v in values) else \
            f"{form} needs whole days for {measure_id}"
    if form == "complete_months":
        if kind != "flow":
            return f"complete_months fits a flow; {measure_id} is a {kind}"
        return None if isinstance(value, int) and 1 <= value <= 12 else \
            f"complete_months needs 1 to 12 for {measure_id}"
    if form == "period":
        return None if kind in ("flow", "projection") else \
            f"a period fits a flow or projection; {measure_id} is a {kind}"
    return f"unknown window form {form} for {measure_id}"


def validate_lens(model, lens):
    """Every problem with one lens, as readable sentences; empty when it is valid."""
    problems = []
    add = problems.append
    for key in ("id", "title", "objective", "polarity", "owner", "checks"):
        if not lens.get(key):
            add(f"{key} is required")
    if problems:
        return problems
    if lens["polarity"] not in POLARITIES:
        add(f"polarity must be one of {', '.join(POLARITIES)}")
    if not isinstance(lens.get("materiality_aed", 0), (int, float)) or \
            lens.get("materiality_aed", 0) < 0:
        add("materiality_aed must be a number of AED, zero or more")
    if not isinstance(lens.get("budget", 3), int) or lens.get("budget", 3) < 1:
        add("budget must be a whole number, one or more")
    levels = organisation(model)
    used = lens.get("use_figures")
    if used:
        other = lenses_of(model).get(used)
        if not other:
            add(f"use_figures names unknown lens {used}")
            return problems
        if other.get("use_figures"):
            add(f"use_figures may not chain: {used} reuses figures itself")
    for measure_id in lens.get("trust_from") or []:
        if measure_id not in model.measures:
            add(f"trust_from names unknown measure {measure_id}")
    try:
        figures = lens_figures(model, lens)
    except (KeyError, TypeError):
        add("figures are malformed")
        return problems
    for name, figure in figures.items():
        if "measure" in figure:
            if figure["measure"] not in model.measures:
                add(f"figure {name} names unknown measure {figure['measure']}")
                continue
            window = figure.get("window", "as_of")
            if isinstance(window, dict) and "complete_months" in window:
                add(f"figure {name}: complete_months is only for a check's own measure")
            elif problem := window_problem(model, figure["measure"], window):
                add(f"figure {name}: {problem}")
        elif "expr" in figure:
            try:
                unknown = names_in(figure["expr"]) - set(figures)
            except ExpressionError as error:
                add(f"figure {name}: {error}")
                continue
            if unknown:
                add(f"figure {name} uses unknown figures {sorted(unknown)}")
            if figure.get("unit", "AED") not in FIGURE_UNITS:
                add(f"figure {name} has unknown unit {figure.get('unit')}")
        else:
            add(f"figure {name} needs a measure or an expr")
    seen = set()
    for check in lens["checks"]:
        problems += [f"check {check.get('id', '?')}: {p}"
                     for p in validate_check(model, lens, check, levels)]
        if check.get("id") in seen:
            add(f"check {check['id']} appears twice")
        seen.add(check.get("id"))
    return problems


def validate_check(model, lens, check, levels):
    problems = []
    add = problems.append
    detector = check.get("detector")
    if not check.get("id"):
        add("id is required")
    if detector not in DETECTORS:
        return problems + [f"detector must be one of {', '.join(DETECTORS)}"]
    layers = check.get("layers", lens.get("layers") or [])
    if layers != [lvl for lvl in levels if lvl in layers]:
        add(f"layers must come from {levels}, top first")
    if check.get("severity", "watch") not in SEVERITIES:
        add(f"severity must be one of {', '.join(SEVERITIES)}")
    if "materiality_aed" in check and (not isinstance(check["materiality_aed"], (int, float))
                                       or check["materiality_aed"] < 0):
        add("materiality_aed must be a number of AED, zero or more")
    if check.get("explain_with") not in (None, *EXPLANATIONS):
        add(f"explain_with must be one of {', '.join(EXPLANATIONS)}")
    if check.get("evidence") not in (None, "drill"):
        add("evidence may only be drill")
    for dimension in check.get("explain_by") or []:
        if dimension not in model.dimensions:
            add(f"explain_by names unknown dimension {dimension}")
    headline = check.get("headline", "")
    fields = {f for _, f, _, _ in string.Formatter().parse(headline) if f}
    if fields - HEADLINE_FIELDS:
        add(f"headline uses unknown fields {sorted(fields - HEADLINE_FIELDS)}")
    if detector == "restatement":
        if check.get("months") != "closed_on_previous_load":
            add("months must be closed_on_previous_load")
        if not isinstance(check.get("tolerance_pct"), (int, float)):
            add("tolerance_pct is required")
        for measure_id in check.get("measures") or []:
            if measure_id not in model.measures:
                add(f"unknown measure {measure_id}")
            elif model.measures[measure_id]["kind"] != "flow" or \
                    not {"business", "entity", "month"} <= set(model.measure_dimensions(
                        measure_id)):
                add(f"{measure_id} must be a flow with business, entity and month")
        if not check.get("measures"):
            add("measures are required")
        return problems
    for key in ("measure", "of"):
        if key in check and check[key] not in model.measures:
            add(f"unknown measure {check[key]}")
    if problems:
        return problems
    if detector == "mix" and not {"measure", "of"} <= set(check):
        return problems + ["mix needs measure and of"]
    if detector != "mix" and ("figure" in check) == ("measure" in check):
        return problems + ["give exactly one of figure or measure"]
    if "figure" in check and check["figure"] not in lens_figures(model, lens):
        return problems + [f"unknown figure {check['figure']}"]
    if "measure" in check:
        window = check.get("window")
        for measure_id in [check["measure"]] + ([check["of"]] if "of" in check else []):
            if problem := window_problem(model, measure_id, window):
                add(problem)
        if detector in ("change", "mix") and isinstance(window, dict) and \
                "complete_months" in window:
            add("change and mix compare one window; complete_months gives several")
    impact = check.get("impact")
    if is_measure(model, impact) and model.measure_unit(impact) != "AED":
        add(f"impact {impact} is not in AED")
    if detector == "threshold":
        bands = check.get("bands") or []
        if not bands:
            add("threshold needs bands")
        for band in bands:
            try:
                band_condition(band)
            except (ValueError, TypeError):
                add(f"band {band} needs exactly one of {', '.join(COMPARISONS)} with a number")
            if band.get("severity", "watch") not in SEVERITIES:
                add(f"band severity must be one of {', '.join(SEVERITIES)}")
            if not band.get("impact") and not impact:
                add("each band needs an impact, or the check needs one")
    elif check.get("bands"):
        add("bands are only for the threshold detector")
    if detector == "change":
        if check.get("compare") != "previous_load":
            add("compare must be previous_load")
        rule = check.get("fires_when") or {}
        if len(rule) != 1 or next(iter(rule)) not in CHANGE_RULES:
            add(f"fires_when needs one of {', '.join(CHANGE_RULES)}")
        if not impact:
            add("change needs an impact")
        if "only_when" in check:
            try:
                band_condition(check["only_when"])
            except (ValueError, TypeError):
                add(f"only_when needs exactly one of {', '.join(COMPARISONS)} with a number")
    if detector == "mix":
        if check.get("compare") != "previous_load":
            add("compare must be previous_load")
        rule = check.get("fires_when") or {}
        if len(rule) != 1 or next(iter(rule)) not in MIX_RULES:
            add(f"fires_when needs one of {', '.join(MIX_RULES)}")
        if model.measure_unit(check["measure"]) != "AED":
            add("mix needs a part in AED")
    try:
        plan = check_plan(model, lens, check)
    except (ValueError, ExpressionError) as error:
        return problems + [str(error)]
    for name in plan["order"]:
        figure = plan["figures"][name]
        if "measure" not in figure:
            continue
        dimensions = model.measure_dimensions(figure["measure"])
        for layer in layers:
            if layer not in dimensions or not model.dimensions[layer].get("filter"):
                add(f"layer {layer} is not a filter of {figure['measure']}")
    return problems


def validate_lenses(model):
    """Raise ValueError naming the first invalid lens; publishing stops on it."""
    for lens_id, lens in lenses_of(model).items():
        problems = validate_lens(model, lens)
        if problems:
            raise ValueError(f"Lens {lens_id} is not valid: " + "; ".join(problems))


# ---------------------------------------------------------------- windows

@dataclass(frozen=True)
class Window:
    key: str | None
    date_from: date | None
    date_to: date | None
    label: str | None


def day_label(day):
    return f"{day.day} {day:%b %Y}"


def month_end(day):
    return (day.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)


def resolve_windows(spec, as_of):
    """The windows a spec gives on a load: several for complete_months, else one."""
    if spec in (None, "as_of"):
        return [Window(None, None, None, f"as of {day_label(as_of)}")]
    (form, value), = spec.items()
    if form == "due_through_days":
        end = as_of + timedelta(days=value)
        return [Window(None, None, end, f"due by {day_label(end)}")]
    if form == "due_between_days":
        start, end = as_of + timedelta(days=value[0]), as_of + timedelta(days=value[1])
        return [Window(None, start, end, range_label(start, end))]
    if form == "complete_months":
        last = as_of if month_end(as_of) == as_of else as_of.replace(day=1) - timedelta(days=1)
        months, current = [], last.replace(day=1)
        for _ in range(value):
            months.append(current)
            current = (current - timedelta(days=1)).replace(day=1)
        return [Window(f"{m:%Y-%m}", m, month_end(m), f"{m:%b %Y}") for m in reversed(months)]
    start, end = resolve_period(value, as_of)
    return [Window(None, start, end, range_label(start, end))]


# ---------------------------------------------------------------- reading the ledger

class Reader:
    """Grouped figures on one load, read with the organisation's full access."""

    def __init__(self, pub, model, job_id=None):
        self.pub, self.model, self.job_id = pub, model, job_id
        self.cache = {}

    def dataset(self, measure, window, dimensions=(), filters=None, limit=None):
        request = MetricRequest(measures=[measure], group_by=list(dimensions),
                                filters=filters or {}, date_from=window.date_from,
                                date_to=window.date_to,
                                limit=limit or (1000 if dimensions else None))
        key = request.model_dump_json()
        if key not in self.cache:
            self.cache[key] = run_request(self.pub, request, None, self.job_id, self.model,
                                          scope=FULL_ACCESS)
        return self.cache[key]

    def grouped(self, measure, window, dimensions=(), filters=None):
        name = measure.lower()
        return {tuple(row.get(d) for d in dimensions): num(row.get(name))
                for row in self.dataset(measure, window, dimensions, filters)["rows"]}


class LensEvaluator(Evaluator):
    """The claim evaluator's decomposition, read with the organisation's full access."""

    def run(self, measure, filters, dimension=None, window=None, pub=None, limit=None):
        pub = pub or self.pub
        start, end = window or (None, None)
        request = MetricRequest(measures=[measure], filters=filters or {},
                                group_by=[dimension] if dimension else [],
                                date_from=start, date_to=end, limit=limit)
        key = (str(pub["id"]), request.model_dump_json())
        if key not in self.cache:
            self.cache[key] = run_request(pub, request, None, self.job_id,
                                          model_for(pub["semantic_version"]), scope=FULL_ACCESS)
        return self.cache[key]


def figure_values(reader, model, plan, window, dimensions):
    """{slice: {figure: value}} for one window and one layer prefix."""
    figures, base, slices = plan["figures"], {}, set()
    for name in plan["order"]:
        figure = figures[name]
        if "measure" not in figure:
            continue
        spec = figure.get("window", "as_of")
        own = window if spec == "check" else resolve_windows(spec, reader.pub["as_of"])[0]
        values = reader.grouped(figure["measure"], own, dimensions, figure.get("filters"))
        base[name] = values
        slices |= {k for k in values if None not in k}
    if not dimensions:
        slices = {()}
    result = {}
    for key in slices:
        values = {}
        for name in plan["order"]:
            figure = figures[name]
            if "measure" in figure:
                value = base[name].get(key)
                if value is None and key not in base[name] and \
                        model.measure_unit(figure["measure"]) == "AED":
                    value = 0.0  # no rows in this slice: nothing scheduled, nothing held
                values[name] = value
            else:
                values[name] = evaluate(figure["expr"], values)
        result[key] = values
    return result


# ---------------------------------------------------------------- evaluation

def slice_text(slice_):
    return "|".join(f"{k}={v}" for k, v in slice_.items()) or "group"


def fingerprint(lens_id, signal):
    parts = [lens_id, signal["check_id"], slice_text(signal["slice"]),
             signal.get("window_key") or "-"]
    if signal.get("measure"):
        parts.append(signal["measure"])
    return ":".join(parts)


def trust_of(states, measures):
    """The weakest sign-off state among the measures, with every reason for review."""
    known = [states[m] for m in measures if m in states]
    if not known:
        return {"state": "reconciled", "label": SIGNOFF_LABELS["reconciled"], "reasons": []}
    rank = {s: i for i, s in enumerate(TRUST_ORDER)}
    worst = min(known, key=lambda s: rank.get(s["state"], 2))
    reasons = list(dict.fromkeys(r for s in known for r in s["reasons"]))
    return {"state": worst["state"], "label": SIGNOFF_LABELS.get(worst["state"],
                                                                  worst["state"]),
            "reasons": reasons}


def materiality(lens, check):
    return float(check.get("materiality_aed", lens.get("materiality_aed", 0)))


class LensRun:
    """One lens evaluated on one load. Holds the readers so every query is run once."""

    def __init__(self, pub, lens, model=None, job_id=None):
        self.pub, self.lens, self.job_id = pub, lens, job_id
        self.model = model or model_for(pub["semantic_version"])
        self.reader = Reader(pub, self.model, job_id)
        self.prev = previous_publication(pub)
        self.prev_reader = Reader(self.prev, model_for(self.prev["semantic_version"]),
                                  job_id) if self.prev else None
        self.states = measure_states(pub)
        self.notes = []

    # -- checks

    def evaluate(self):
        signals = []
        for check in self.lens["checks"]:
            trust = trust_of(self.states, check_measures(self.model, self.lens, check))
            if check["detector"] == "restatement":
                found = self.restatements(check)
            else:
                found = self.layered(check)
            for signal in found:
                signal["trust"] = trust
                signal["fingerprint"] = fingerprint(self.lens["id"], signal)
            signals += found
        locate(signals)
        return signals

    def layered(self, check):
        plan = check_plan(self.model, self.lens, check)
        layers = check.get("layers", self.lens.get("layers") or [])
        prefixes = [tuple(layers[:i]) for i in range(len(layers) + 1)]
        windows = resolve_windows(check.get("window"), self.pub["as_of"]) \
            if "window" in check else [Window(None, None, None, None)]
        compares = check["detector"] in ("change", "mix")
        if compares and not self.prev:
            self.notes.append(f"{check['id']}: no earlier load to compare with")
            return []
        signals = []
        for window in windows:
            prior = resolve_windows(check.get("window"), self.prev["as_of"])[0] \
                if compares and "window" in check else window
            for dimensions in prefixes:
                now = figure_values(self.reader, self.model, plan, window, dimensions)
                before = figure_values(self.prev_reader, self.model, plan, prior, dimensions) \
                    if compares else {}
                for key, values in now.items():
                    signals.append(self.signal(check, plan, window, dimensions, key, values,
                                               before.get(key)))
        return signals

    def signal(self, check, plan, window, dimensions, key, values, before):
        detector, main = check["detector"], plan["main"]
        value, previous, limit, band = values.get(main), None, None, None
        severity = check.get("severity", "watch")
        matched, impact = False, None
        env = dict(values, value=value, previous=None, threshold=None)
        if detector == "threshold":
            band = threshold(value, check["bands"])
            if band:
                matched = True
                limit = band_condition(band)[1]
                severity = band.get("severity", severity)
                env["threshold"] = limit
                impact = evaluate(band.get("impact") or plan["impact"], env)
        elif detector == "change":
            previous = (before or {}).get(main)
            env["previous"] = previous
            matched = change(value, previous, check["fires_when"])
            if matched and check.get("only_when"):
                # A fall matters near the danger zone, not from 24 times cover to 10.
                matched = threshold(value, [check["only_when"]]) is not None
            if matched:
                impact = evaluate(plan["impact"], env)
        elif detector == "mix":
            before = before or {}
            matched, value, previous = mix(values.get("_part"), values.get("_whole"),
                                           before.get("_part"), before.get("_whole"),
                                           check["fires_when"])
            part, part_before = values.get("_part"), before.get("_part")
            if matched and part is not None and part_before is not None:
                impact = abs(part - part_before)
        floor = materiality(self.lens, check)
        fired = bool(matched and impact is not None and impact > 0 and impact >= floor)
        reason = None
        if matched and not fired:
            reason = "below materiality"
        context = {}
        if detector == "mix" and before:
            context["part_before"] = before.get("_part")
        return {
            "check_id": check["id"], "slice": dict(zip(dimensions, key)),
            "depth": len(dimensions), "window_key": window.key, "window_label": window.label,
            "window": [window.date_from, window.date_to], "value": value,
            "previous": previous, "threshold": limit, "unit": plan["unit"],
            "impact": impact, "severity": severity, "matched": matched, "fired": fired,
            "reason": reason, "figures": values, "context": context,
        }

    def closed_months(self):
        """(business, entity, month) closed in the period-close register on the previous
        load. Months that ended but are still open take late postings as a matter of course."""
        with analytics_connection(self.prev, scope=FULL_ACCESS) as conn:
            rows = all_rows("""SELECT DISTINCT business, entity_name, month
                               FROM analytics.v_period_close WHERE close_status = 'Closed'""",
                            connection=conn)
        return {(r["business"], r["entity_name"], str(r["month"])[:7]) for r in rows}

    def restatements(self, check):
        if not self.prev:
            self.notes.append(f"{check['id']}: no earlier load to compare with")
            return []
        closed = self.closed_months()
        if not closed:
            return []
        months = sorted({m for _, _, m in closed})
        start = date.fromisoformat(months[0] + "-01")
        window = Window(None, start, month_end(date.fromisoformat(months[-1] + "-01")), None)
        dimensions = ("business", "entity", "month")
        floor = materiality(self.lens, check)
        signals = []
        for measure_id in check["measures"]:
            def by_month(values):
                return {(b, e, str(m)[:7]): v for (b, e, m), v in values.items()}

            now = by_month(self.reader.grouped(measure_id, window, dimensions))
            then = by_month(self.prev_reader.grouped(measure_id, window, dimensions))
            for key in sorted(closed & (set(now) | set(then))):
                business, entity, month = key
                value, previous = now.get(key) or 0.0, then.get(key) or 0.0
                matched = restated(value, previous, check["tolerance_pct"])
                impact = abs(value - previous)
                fired = matched and impact >= floor
                first = date.fromisoformat(month + "-01")
                signals.append({
                    "check_id": check["id"], "slice": {"business": business, "entity": entity},
                    "depth": 2, "window_key": month, "window_label": f"{first:%b %Y}",
                    "window": [first, month_end(first)], "measure": measure_id,
                    "value": value, "previous": previous, "threshold": None, "unit": "AED",
                    "impact": impact, "severity": check.get("severity", "high"),
                    "matched": matched, "fired": fired,
                    "reason": "below materiality" if matched and not fired else None,
                    "figures": {measure_id: value}, "context": {},
                })
        return signals

    # -- explanation

    def next_dimension(self, check, signal, measure_id):
        layers = check.get("layers", self.lens.get("layers") or [])
        available = set(self.model.measure_dimensions(measure_id))
        taken = set(signal["slice"])
        for dimension in check.get("explain_by") or []:
            if dimension not in taken and dimension in available:
                return dimension
        for layer in layers[signal["depth"]:]:
            if layer not in taken and layer in available:
                return layer
        for dimension in self.model.measures[measure_id].get("drill_path", []):
            if dimension not in taken and dimension in available and \
                    not self.model.dimensions[dimension].get("time"):
                return dimension
        return None

    def explain(self, signal):
        check = next(c for c in self.lens["checks"] if c["id"] == signal["check_id"])
        how = check.get("explain_with")
        window = Window(signal["window_key"], *signal["window"], signal["window_label"])
        filters = {k: v for k, v in signal["slice"].items()}
        evidence = {"figures": signal["figures"], "explanation": None, "rows": None}
        if how == "breakdown":
            impact = check.get("impact")
            measure_id = impact if is_measure(self.model, impact) else check.get("measure")
            dimension = measure_id and self.next_dimension(check, signal, measure_id)
            if dimension:
                values = self.reader.grouped(measure_id, window, (dimension,), filters)
                rows = [{"member": str(k[0]), "value": v} for k, v in values.items()
                        if k[0] is not None and v]
                total = sum(r["value"] for r in rows)
                rows.sort(key=lambda r: abs(r["value"]), reverse=True)
                for row in rows:
                    row["share"] = row["value"] / total * 100 if total else None
                evidence["explanation"] = {
                    "kind": "breakdown", "measure": measure_id,
                    "measure_label": self.model.measures[measure_id]["label"],
                    "dimension": dimension,
                    "dimension_label": self.model.dimensions[dimension]["label"],
                    "unit": self.model.measure_unit(measure_id), "rows": rows[:8],
                    "others": len(rows[8:])}
        elif how == "decompose" and self.prev and signal.get("previous") is not None:
            measure_id = signal.get("measure") or check.get("measure")
            dimension = measure_id and self.next_dimension(check, signal, measure_id)
            if dimension:
                evaluator = LensEvaluator(self.pub, job_id=self.job_id)
                span = (window.date_from, window.date_to)
                now = self.reader.grouped(measure_id, window, (), filters).get(())
                then = self.prev_reader.grouped(measure_id, window, (), filters).get(())
                delta = None if now is None or then is None else now - then
                move = {"prior": (self.prev, span, f"load of {day_label(self.prev['as_of'])}"),
                        "window": span, "delta": delta}
                result = evaluator.decompose(measure_id, filters, dimension, move)
                if result:
                    result.pop("all_rows", None)
                    evidence["explanation"] = dict(
                        result, kind="decomposition", measure=measure_id,
                        measure_label=self.model.measures[measure_id]["label"])
        if check.get("evidence") == "drill":
            measure_id = check.get("measure") or check.get("impact")
            drilled = drill(self.pub, measure_id, filters=filters, limit=20,
                            job_id=self.job_id, scope=FULL_ACCESS)
            evidence["rows"] = {"columns": drilled["rows"]["columns"],
                                "column_metadata": drilled["rows"]["column_metadata"],
                                "rows": drilled["rows"]["rows"],
                                "row_total": drilled["row_total"]}
        return evidence

    # -- words

    def headline(self, signal):
        check = next(c for c in self.lens["checks"] if c["id"] == signal["check_id"])
        unit = signal["unit"]
        measure = signal.get("measure") or check.get("measure")
        delta = None if signal["value"] is None or signal["previous"] is None else \
            signal["value"] - signal["previous"]
        fields = {
            "slice": slice_label(signal["slice"]), "value": show(signal["value"], unit),
            "threshold": show(signal["threshold"], unit),
            "window": signal["window_label"] or "", "impact": show(signal["impact"], "AED"),
            "previous": show(signal["previous"], unit),
            "delta": show(delta, unit, signed=True),
            "measure": self.model.measures[measure]["label"].lower() if measure else "",
            "previous_load": day_label(self.prev["as_of"]) if self.prev else "",
        }
        template = check.get("headline") or "{slice}: " + check.get("title", check["id"])
        words = template.format(**fields)
        return words[:1].upper() + words[1:]


ORGANISATION_ORDER = ("business", "entity", "project")


def ordered_slice(slice_):
    """A slice in organisation order, top first. jsonb stores keys shortest first, so a
    slice read back from the database comes as {project, business}."""
    slice_ = slice_ or {}
    keys = sorted(slice_, key=lambda k: (ORGANISATION_ORDER.index(k)
                                         if k in ORGANISATION_ORDER else len(ORGANISATION_ORDER), k))
    return {k: slice_[k] for k in keys}


def slice_label(slice_):
    return str(list(ordered_slice(slice_).values())[-1]) if slice_ else "The group"


def show(value, unit, signed=False):
    if value is None:
        return "not available"
    sign = "+" if signed and value > 0 else ""
    if unit == "x":
        return f"{sign}{value:,.2f}×"
    if unit == "days":
        return f"{sign}{value:,.0f} days"
    meta = {"unit": "AED"} if unit == "AED" else {"unit": "%"} if unit == "%" else \
        {"numeric": True}
    return sign + format_value(value, meta)


def locate(signals):
    """Keep each fired signal at the layer where someone can act on it.

    Top down: when the fired children of a fired signal together carry at least
    LOCATE_SHARE of its impact, the children replace it, each naming it as context, and each
    child is settled the same way. Otherwise the signal stays, with its largest children
    attached as the spread, and every fired signal below it folds into it. A signal that
    fires under a quiet parent starts its own settling: the total above it hid it."""
    def group(s):
        return (s["check_id"], s.get("window_key"), s.get("measure"))

    def key(s):
        return (group(s), tuple(s["slice"].items()))

    index = {key(s): s for s in signals}
    children = {}
    for s in signals:
        s.setdefault("absorbed_by", [])
        if s["depth"]:
            parent = (group(s), tuple(s["slice"].items())[:-1])
            children.setdefault(parent, []).append(s)

    def fold(node, into):
        for child in children.get(key(node), []):
            if child["fired"] and not child["absorbed_by"]:
                child["absorbed_by"].append(slice_text(into["slice"]))
            fold(child, into)

    def settle(node):
        kids = [c for c in children.get(key(node), []) if c["fired"]]
        covered = sum(c["impact"] for c in kids)
        if kids and covered >= LOCATE_SHARE * node["impact"]:
            node["absorbed_by"] += [slice_text(c["slice"]) for c in kids]
            for child in kids:
                child["context"]["parent"] = {
                    "slice": node["slice"], "label": slice_label(node["slice"]),
                    "value": node["value"], "impact": node["impact"],
                    "share": child["impact"] / node["impact"] if node["impact"] else None}
                settle(child)
            return
        fold(node, node)
        sized = [(c, c["impact"] if c["impact"] is not None else c["figures"].get("_impact"))
                 for c in children.get(key(node), [])]
        sized = sorted(((c, v) for c, v in sized if v), key=lambda p: abs(p[1]), reverse=True)
        if sized:
            node["context"]["spread"] = {
                "count": len(sized),
                "top": [{"slice": c["slice"], "label": slice_label(c["slice"]),
                         "value": c["value"], "impact": v} for c, v in sized[:3]]}

    for signal in sorted(signals, key=lambda s: s["depth"]):
        if not signal["fired"] or signal["absorbed_by"]:
            continue
        parent = index.get((group(signal), tuple(signal["slice"].items())[:-1])) \
            if signal["depth"] else None
        if parent is None or not parent["fired"]:
            settle(signal)
    return [s for s in signals if s["fired"] and not s["absorbed_by"]]


# ---------------------------------------------------------------- lifecycle

def lifecycle_point(conn, lens_id, pub):
    """(historical, prior publication id) for a run of this lens on this load.

    A run on a load older than the newest one this lens has reconciled records its signals
    but moves no finding, so re-activating an old load cannot rewind the findings."""
    latest = one("""SELECT max(as_of) AS as_of FROM ops.lens_runs
                    WHERE lens_id=:l AND status='succeeded' AND NOT historical""",
                 {"l": lens_id}, conn)
    historical = bool(latest and latest["as_of"] and pub["as_of"] < latest["as_of"])
    prior = one("""SELECT publication_id FROM ops.lens_runs
                   WHERE lens_id=:l AND status='succeeded' AND NOT historical AND as_of<:a
                   ORDER BY as_of DESC LIMIT 1""", {"l": lens_id, "a": pub["as_of"]}, conn)
    return historical, str(prior["publication_id"]) if prior else None


def plan_findings(lens, pub_id, kept, existing, prior_pub_id):
    """What happens to each finding of a lens on this run. Pure: no database.

    kept: located, fired signals by fingerprint. existing: this lens's finding rows by
    fingerprint. Returns {fingerprint: {op, event, detail, status, escalated, seen_count,
    novelty}}; op is create, update or resolve."""
    plans = {}
    for fp, signal in kept.items():
        row = existing.get(fp)
        if row is None:
            plans[fp] = dict(op="create", event="opened", detail={}, status="open",
                             escalated=False, seen_count=1, novelty="new")
            continue
        same_load = str(row["last_publication_id"]) == pub_id
        consecutive = prior_pub_id is not None and str(row["last_publication_id"]) == prior_pub_id
        seen = row["seen_count"] if same_load else row["seen_count"] + 1
        rose = SEVERITY_RANK[signal["severity"]] > SEVERITY_RANK[row["severity"]]
        if row["status"] == "resolved":
            plans[fp] = dict(op="update", event="reopened", detail={"was": "resolved"},
                             status="open", escalated=False, seen_count=seen, novelty="new")
        elif row["status"] == "dismissed":
            grown = row["dismissed_impact_aed"] is not None and signal["impact"] > \
                REOPEN_FACTOR * float(row["dismissed_impact_aed"])
            if grown:
                plans[fp] = dict(op="update", event="reopened",
                                 detail={"was": "dismissed", "reason": "worse since dismissed",
                                         "dismissed_impact_aed": float(
                                             row["dismissed_impact_aed"]),
                                         "impact_aed": signal["impact"]},
                                 status="open", escalated=False, seen_count=seen,
                                 novelty="new")
            else:
                plans[fp] = dict(op="update", event=None if same_load else "seen", detail={},
                                 status="dismissed", escalated=row["escalated"],
                                 seen_count=seen, novelty="persisting")
        elif same_load:
            plans[fp] = dict(op="update", event=None, detail={}, status=row["status"],
                             escalated=row["escalated"], seen_count=seen,
                             novelty="escalated" if row["escalated"] else "persisting")
        elif (consecutive and not row["escalated"]) or rose:
            plans[fp] = dict(op="update", event="escalated",
                             detail={"severity_from": row["severity"],
                                     "severity_to": signal["severity"],
                                     "consecutive_loads": consecutive},
                             status=row["status"], escalated=True, seen_count=seen,
                             novelty="escalated")
        else:
            plans[fp] = dict(op="update", event="seen", detail={}, status=row["status"],
                             escalated=row["escalated"], seen_count=seen, novelty="persisting")
    for fp, row in existing.items():
        if fp not in kept and row["status"] in ("open", "acknowledged"):
            plans[fp] = dict(op="resolve", event="resolved", detail={}, status="resolved",
                             escalated=row["escalated"], seen_count=row["seen_count"],
                             novelty=None)
    return plans


def score(signal, novelty):
    weight = TRUST_WEIGHT.get(signal["trust"]["state"], 0.8)
    return float(signal["impact"] or 0) * weight * NOVELTY.get(novelty or "persisting", 0.7)


def surfaced(lens, kept, plans):
    """The fingerprints the brief shows: the top `budget` open findings by score."""
    ranked = sorted((fp for fp, p in plans.items() if p["op"] != "resolve"
                     and p["status"] == "open" and fp in kept),
                    key=lambda fp: score(kept[fp], plans[fp]["novelty"]), reverse=True)
    return ranked[:int(lens.get("budget", 3))]


def existing_findings(conn, lens_id, lock=False):
    rows = all_rows("SELECT * FROM app.findings WHERE lens_id=:l"
                    + (" FOR UPDATE" if lock else ""), {"l": lens_id}, conn)
    return {r["fingerprint"]: dict(r) for r in rows}


# ---------------------------------------------------------------- narration

LENS_QUESTION = ("Explain this finding from a standing data lens for a finance leader: what "
                 "the lens watches, what it found and where, how large it is, and what to "
                 "look at next.")


def evidence_datasets(model, lens, signal, evidence):
    plan_names = {"_value": "Value", "_impact": "Impact", "_part": "Part", "_whole": "Whole"}
    rows = [{"figure": "Finding value", "value": signal["value"],
             "unit": "AED" if signal["unit"] == "AED" else
             "%" if signal["unit"] == "%" else None,
             "format": "money" if signal["unit"] == "AED" else
             "percent" if signal["unit"] == "%" else "number"},
            {"figure": "Impact", "value": signal["impact"], "unit": "AED", "format": "money"}]
    if signal["previous"] is not None:
        rows.append({"figure": "Previous value", "value": signal["previous"],
                     "unit": rows[0]["unit"], "format": rows[0]["format"]})
    if signal["threshold"] is not None:
        rows.append({"figure": "Threshold", "value": signal["threshold"],
                     "unit": rows[0]["unit"], "format": rows[0]["format"]})
    figures = lens_figures(model, lens)
    for name, value in signal["figures"].items():
        figure = figures.get(name)
        if figure is None or value is None:
            continue
        unit = figure_unit(model, figure)
        rows.append({"figure": figure_label(model, name, figure) if name not in plan_names
                     else plan_names[name], "value": value,
                     "unit": "AED" if unit == "AED" else "%" if unit == "%" else None,
                     "format": "money" if unit == "AED" else "percent" if unit == "%"
                     else "number"})
    datasets = [{"title": "Finding figures", "columns": ["figure", "value"],
                 "column_metadata": {"figure": {"label": "Figure"},
                                     "value": {"label": "Value", "numeric": True}},
                 "rows": rows}]
    explanation = evidence.get("explanation")
    if explanation and explanation.get("rows"):
        money = explanation.get("unit") == "AED" or explanation.get("value_unit") == "AED"
        key = "contribution" if explanation["kind"] == "decomposition" else "value"
        datasets.append({
            "title": f"{explanation['measure_label']} by "
                     f"{explanation['dimension_label'].lower()}",
            "columns": ["member", key, "share"],
            "column_metadata": {
                "member": {"label": explanation["dimension_label"]},
                key: {"label": "Contribution" if key == "contribution" else "Value",
                      "numeric": True, "unit": "AED" if money else None,
                      "format": "money" if money else "number"},
                "share": {"label": "Share", "numeric": True, "unit": "%",
                          "format": "percent"}},
            "rows": [{"member": r["member"], key: r.get(key),
                      "share": None if r.get("share") is None else
                      (r["share"] * 100 if key == "contribution" else r["share"])}
                     for r in explanation["rows"]]})
    return datasets


TERM = re.compile(r"(?<![\w.])(\d[\d,.]*%?)[ -]([A-Za-z]+)")


def lens_terms(lens, check):
    """Phrases with digits from the lens's own words ("13 weeks", "13-week", "90% of"),
    which the narrative may copy: they describe the objective, not a ledger figure."""
    terms = set()
    template = re.sub(r"\{[a-z_]+\}", " ", check.get("headline") or "")
    for words in (lens.get("objective"), check.get("title"), lens.get("title"), template):
        for number, word in TERM.findall(words or ""):
            stem = word[:-1] if word.endswith("s") else word
            for form in (stem, stem + "s"):
                terms |= {f"{number} {form}", f"{number}-{form}"}
    return sorted(terms)


def narrate(llm, model, lens, pub, signal, evidence, headline):
    """A narrative for one surfaced finding, or None. Never raises: a lens run does not
    depend on the model."""
    from app.ai import context_values, explain

    try:
        check = next(c for c in lens["checks"] if c["id"] == signal["check_id"])
        context = {"lens": lens["title"], "objective": lens["objective"],
                   "polarity": lens["polarity"], "check": check.get("title", check["id"]),
                   "where": slice_label(signal["slice"]), "period": signal["window_label"],
                   "severity": signal["severity"], "trust": signal["trust"],
                   # Where it was located, by name only: the parent's figures may lie
                   # outside what a reader of this finding may see.
                   "located_under": (signal["context"].get("parent") or {}).get("label")}
        values = context_values(pub)
        for i, term in enumerate(lens_terms(lens, check)):
            values[f"lens_term_{i}"] = (term, {"format": "text"})
        if signal["window_label"]:
            values["period"] = (signal["window_label"], {"format": "text"})
        return explain(llm, LENS_QUESTION, evidence_datasets(model, lens, signal, evidence),
                       context, task="lens_finding", context_values=values)
    except Exception as error:  # noqa: BLE001 - narration is optional by design
        logger.warning(json.dumps({"event": "lens_narration_failed", "lens": lens["id"],
                                   "fingerprint": signal["fingerprint"],
                                   "error_type": type(error).__name__}))
        return None


# ---------------------------------------------------------------- jobs

def run_lens_job(payload, pub, job_id, llm, emit):
    """Evaluate one lens on one load; findings are written when the job finishes."""
    model = model_for(pub["semantic_version"])
    lens = lenses_of(model).get(payload["lens_id"])
    if not lens:
        raise ServiceError("not_found", "That lens is not in the published model.", 404)
    emit("evaluating", {"lens_id": lens["id"]})
    run = LensRun(pub, lens, model, job_id)
    signals = run.evaluate()
    kept = {s["fingerprint"]: s for s in signals if s["fired"] and not s["absorbed_by"]}
    emit("explaining", {"findings": len(kept)})
    evidence, headlines = {}, {}
    for fp, signal in kept.items():
        evidence[fp] = run.explain(signal)
        headlines[fp] = run.headline(signal)
    with engine().connect() as conn:
        historical, prior = lifecycle_point(conn, lens["id"], pub)
        existing = existing_findings(conn, lens["id"])
    narratives = {}
    if not historical:
        plans = plan_findings(lens, str(pub["id"]), kept, existing, prior)
        chosen = surfaced(lens, kept, plans)
        try:
            llm.require_chat()
            ready = True
        except Exception:  # noqa: BLE001 - no model configured: code headlines stand
            ready = False
        if ready and chosen:
            emit("narrating", {"findings": len(chosen)})
            for fp in chosen:
                narratives[fp] = narrate(llm, model, lens, pub, kept[fp], evidence[fp],
                                         headlines[fp])
    return {
        "status": "succeeded", "type": "lens_run", "lens_id": lens["id"],
        "lens_version": lens_version(lens), "as_of": str(pub["as_of"]),
        "signals": json_safe(signals), "evidence": json_safe(evidence),
        "headlines": headlines, "narratives": json_safe(narratives), "notes": run.notes,
    }


def persist_lens_run(conn, job, result):
    """Write the run, its signals and the finding lifecycle inside the job's lease."""
    pub_id = str(job["publication_id"])
    pub = one("""SELECT p.id, b.as_of FROM ops.publications p JOIN ops.batches b
                 ON b.id=p.batch_id WHERE p.id=:p""", {"p": pub_id}, conn)
    lens_id = result["lens_id"]
    model = model_for(one("SELECT semantic_version FROM ops.publications WHERE id=:p",
                          {"p": pub_id}, conn)["semantic_version"])
    lens = lenses_of(model)[lens_id]
    conn.execute(text("SELECT pg_advisory_xact_lock(hashtext(:k))"), {"k": f"lens:{lens_id}"})
    historical, prior = lifecycle_point(conn, lens_id, pub)
    signals = result.pop("signals")
    evidence, headlines = result.pop("evidence"), result.pop("headlines")
    narratives = result.pop("narratives")
    kept = {s["fingerprint"]: s for s in signals if s["fired"] and not s["absorbed_by"]}
    conn.execute(text("DELETE FROM ops.lens_runs WHERE lens_id=:l AND publication_id=:p"),
                 {"l": lens_id, "p": pub_id})
    run_id = uuid4()
    rank = {s: i for i, s in enumerate(TRUST_ORDER)}
    trust = min((s["trust"] for s in signals), default={},
                key=lambda t: rank.get(t["state"], 2))
    conn.execute(
        text("""INSERT INTO ops.lens_runs(id,lens_id,lens_version,publication_id,as_of,job_id,
                status,historical,trust,stats,finished_at)
                VALUES(:id,:l,:v,:p,:a,:j,'succeeded',:h,CAST(:t AS jsonb),
                       CAST(:s AS jsonb),now())"""),
        {"id": run_id, "l": lens_id, "v": result["lens_version"], "p": pub_id,
         "a": pub["as_of"], "j": job["id"], "h": historical, "t": json_param(trust),
         "s": json_param({"signals": len(signals), "fired": sum(s["fired"] for s in signals),
                          "findings": len(kept), "notes": result.get("notes", [])})})
    for signal in signals:
        conn.execute(
            text("""INSERT INTO ops.lens_signals(run_id,fingerprint,check_id,slice,window_key,
                    fired,kept,severity,impact_aed,value,previous,trust,reason)
                    VALUES(:r,:f,:c,CAST(:s AS jsonb),:w,:fired,:kept,:sev,:i,:v,:pv,
                           CAST(:t AS jsonb),:reason)"""),
            {"r": run_id, "f": signal["fingerprint"], "c": signal["check_id"],
             "s": json_param(signal["slice"]), "w": signal.get("window_key"),
             "fired": signal["fired"], "kept": signal["fingerprint"] in kept,
             "sev": signal["severity"] if signal["matched"] else None,
             "i": signal["impact"], "v": signal["value"], "pv": signal["previous"],
             "t": json_param(signal["trust"]), "reason": signal.get("reason")})
    summary = {"status": "succeeded", "type": "lens_run", "lens_id": lens_id,
               "run_id": str(run_id), "as_of": str(pub["as_of"]), "historical": historical,
               "signals": len(signals), "findings": len(kept)}
    if historical:
        return summary
    existing = existing_findings(conn, lens_id, lock=True)
    plans = plan_findings(lens, pub_id, kept, existing, prior)
    chosen = set(surfaced(lens, kept, plans))
    for fp, plan in plans.items():
        if plan["op"] == "resolve":
            row = existing[fp]
            conn.execute(text("""UPDATE app.findings SET status='resolved',
                                 resolved_publication_id=:p, surfaced_publication_id=NULL,
                                 updated_at=now() WHERE id=:id"""),
                         {"p": pub_id, "id": row["id"]})
            add_event(conn, row["id"], pub_id, "resolved", "system", {})
            continue
        signal = kept[fp]
        values = {
            "severity": signal["severity"], "status": plan["status"],
            "escalated": plan["escalated"], "slice": json_param(signal["slice"]),
            "window_key": signal.get("window_key"), "window_label": signal["window_label"],
            "measures": check_measures(model, lens, next(
                c for c in lens["checks"] if c["id"] == signal["check_id"])),
            "impact": signal["impact"], "value": signal["value"],
            "previous": signal["previous"], "unit": signal["unit"],
            "headline": headlines[fp], "narrative": json_param(narratives.get(fp)),
            "evidence": json_param(dict(evidence[fp], context=signal["context"],
                                        threshold=signal["threshold"],
                                        measure=signal.get("measure"))),
            "trust": json_param(signal["trust"]), "score": score(signal, plan["novelty"]),
            "surfaced": pub_id if fp in chosen else None, "p": pub_id,
            "seen": plan["seen_count"],
        }
        if plan["op"] == "create":
            finding_id = conn.execute(text("""
                INSERT INTO app.findings(fingerprint,lens_id,check_id,polarity,severity,status,
                    escalated,slice,window_key,window_label,measures,impact_aed,value,previous,
                    unit,headline,narrative,evidence,trust,owner,score,surfaced_publication_id,
                    first_publication_id,last_publication_id,seen_count)
                VALUES(:fp,:l,:c,:pol,:severity,:status,:escalated,CAST(:slice AS jsonb),
                    :window_key,:window_label,:measures,:impact,:value,:previous,:unit,:headline,
                    CAST(:narrative AS jsonb),CAST(:evidence AS jsonb),CAST(:trust AS jsonb),
                    :owner,:score,:surfaced,:p,:p,:seen) RETURNING id"""),
                dict(values, fp=fp, l=lens_id, c=signal["check_id"], pol=lens["polarity"],
                     owner=lens["owner"])).scalar_one()
        else:
            finding_id = existing[fp]["id"]
            conn.execute(text("""
                UPDATE app.findings SET severity=:severity,status=:status,escalated=:escalated,
                    slice=CAST(:slice AS jsonb),window_key=:window_key,
                    window_label=:window_label,measures=:measures,impact_aed=:impact,
                    value=:value,previous=:previous,unit=:unit,headline=:headline,
                    narrative=CAST(:narrative AS jsonb),evidence=CAST(:evidence AS jsonb),
                    trust=CAST(:trust AS jsonb),score=:score,surfaced_publication_id=:surfaced,
                    last_publication_id=:p,seen_count=:seen,
                    resolved_publication_id=CASE WHEN :status='open' THEN NULL
                                                 ELSE resolved_publication_id END,
                    updated_at=now() WHERE id=:id"""), dict(values, id=finding_id))
        if plan["event"]:
            add_event(conn, finding_id, pub_id, plan["event"], "system", plan["detail"])
    summary["surfaced"] = sorted(chosen)
    return summary


def add_event(conn, finding_id, pub_id, kind, actor, detail):
    conn.execute(text("""INSERT INTO app.finding_events(finding_id,publication_id,kind,actor,
                         detail) VALUES(:f,:p,:k,:a,CAST(:d AS jsonb))"""),
                 {"f": finding_id, "p": pub_id, "k": kind, "a": actor,
                  "d": json_param(detail)})


def schedule_runs(pub, user_id=None):
    """Queue one lens run per lens for a load, unless one is queued, running or done."""
    from app.identity import current_user
    from app.jobs import event

    model = model_for(pub["semantic_version"])
    queued = []
    with engine().begin() as conn:
        conn.execute(text("SELECT pg_advisory_xact_lock(hashtext(:k))"),
                     {"k": f"lens-schedule:{pub['id']}"})
        for lens_id in lenses_of(model):
            if one("""SELECT 1 FROM ops.jobs WHERE kind=:k AND publication_id=:p
                      AND payload->>'lens_id'=:l
                      AND status IN ('queued','running','retrying','succeeded')""",
                   {"k": JOB_KIND, "p": pub["id"], "l": lens_id}, conn):
                continue
            job_id = uuid4()
            payload = {"lens_id": lens_id, "_request": {"lens_id": lens_id}}
            conn.execute(text("""INSERT INTO ops.jobs(id,user_id,kind,publication_id,payload)
                                 VALUES(:id,:u,:k,:p,CAST(:payload AS jsonb))"""),
                         {"id": job_id, "u": user_id or current_user(), "k": JOB_KIND,
                          "p": pub["id"], "payload": json_param(payload)})
            event(job_id, "queued", connection=conn)
            queued.append(str(job_id))
    return queued


# ---------------------------------------------------------------- reading findings

@lru_cache(maxsize=16)
def _project_names(batch_id, as_of):
    pub = {"batch_id": batch_id, "as_of": as_of}
    with analytics_connection(pub, scope=FULL_ACCESS) as conn:
        return {r["project"]: r["project_name"] for r in all_rows(
            "SELECT project, project_name FROM analytics.v_projects", connection=conn)}


def project_names(pub):
    """Project code to name on a load. Access lists hold codes; slices hold names."""
    return _project_names(str(pub["batch_id"]), str(pub["as_of"]))


def reader_rows(finding):
    """The rows the current actor may read every figure of this finding on: none when one of its
    domains is closed to them, since its headline and evidence name its figures."""
    from app.modules.figures.domains import domains_of_measures, rows_open
    from app.platform.actor import DOMAINS, current_actor

    return rows_open(current_actor(), domains_of_measures(finding["measures"] or []) or DOMAINS)


def readable(findings, names=None):
    """The findings the current actor may see. Each one answered counts as read, so a brief or
    an answer that quotes it is stored with its domains."""
    from app.modules.figures.domains import domains_of_measures
    from app.platform.actor import record_read

    shown = []
    for finding in findings:
        rows = reader_rows(finding)
        if rows != () and visible(finding, rows, names):
            record_read(domains_of_measures(finding["measures"] or []), rows)
            shown.append(finding)
    return shown


def visible(finding, person, names=None):
    """Whether a person may see a finding. A slice must sit inside the person's businesses
    and projects; a group or entity-only finding needs access to everything it totals. `person`
    is the rows open to them (`reader_rows`), or a persona's businesses and projects."""
    if not isinstance(person, dict):
        place = finding["slice"] or {}
        return person == "*" or any(
            grant.business == place.get("business") and (
                grant.projects is None or place.get("project") in
                {*grant.projects, *((names or {}).get(code) for code in grant.projects)} - {None})
            for grant in person)
    businesses, projects = person.get("businesses"), person.get("projects")
    if businesses is None and projects is None:
        return True
    slice_ = finding["slice"] or {}
    if businesses is not None and slice_.get("business") not in businesses:
        return False
    if projects is not None:
        allowed = set(projects) | {(names or {}).get(code) for code in projects}
        if slice_.get("project") not in allowed:
            return False
    return True


def rows_readable(finding, rows, names=None):
    """Whether the current actor opens the view a finding's drill rows were read from."""
    from app.modules.figures.domains import domains_of_views, rows_open
    from app.platform.actor import current_actor

    views = {source.split(".")[0] for column in (rows.get("column_metadata") or {}).values()
             for source in column.get("source_columns") or []}
    return bool(views) and visible(
        finding, rows_open(current_actor(), domains_of_views(sorted(views))), names)


def redact(finding, person, names=None):
    """A finding as one person may read it. Figures are computed with full access, and
    the place a finding was located from (its parent, or the parts its impact spreads
    across) can lie outside the person's access: those are dropped. Breakdowns,
    decompositions and drill rows are already filtered to the finding's own slice. The drill
    rows also need the domains of the view they came from."""
    evidence = dict(finding.get("evidence") or {})
    if evidence.get("rows") and not isinstance(person, dict) and not rows_readable(
            finding, evidence["rows"], names):
        evidence["rows"] = dict(evidence["rows"], rows=[], row_total=0, closed=True)
    context = dict(evidence.get("context") or {})
    parent = context.get("parent")
    if parent and not visible({"slice": parent.get("slice") or {}}, person, names):
        context.pop("parent")
    spread = context.get("spread")
    if spread:
        top = [t for t in spread.get("top", [])
               if visible({"slice": t.get("slice") or {}}, person, names)]
        if top:
            context["spread"] = dict(spread, top=top, count=len(top)
                                     if len(top) < len(spread.get("top", [])) else spread["count"])
        else:
            context.pop("spread")
    evidence["context"] = context
    return dict(finding, evidence=evidence)


def task_target(model, lens, finding):
    """(measure, filters, period, op, target) for a task raised from a finding, or None
    when the finding has no single figure to move (a derived figure or a restatement)."""
    check = next((c for c in lens["checks"] if c["id"] == finding["check_id"]), None)
    if not check or check["detector"] in ("restatement", "change") or "measure" not in check:
        return None
    filters = dict(finding["slice"] or {})
    period = finding["window_key"]
    if check["detector"] == "mix":
        before = (finding["evidence"].get("context") or {}).get("part_before")
        return None if before is None else (check["measure"], filters, None, "lte", before)
    limits = [band_condition(b) for b in check["bands"]]
    if all(op in ("lt", "le") for op, _ in limits):
        return check["measure"], filters, period, "gte", max(v for _, v in limits)
    if all(op in ("gt", "ge") for op, _ in limits):
        return check["measure"], filters, period, "lte", min(v for _, v in limits)
    return None
