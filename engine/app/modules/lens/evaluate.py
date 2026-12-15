"""What each lens found on a load, as observations: the same shape for a shipped lens (whose signals app.lenses already
computed and wrote) and for one made in the app (evaluated here). Read with the organisation's full access, as every lens
is; a person's access is applied when a signal is read (`signals.readable`).

An app lens holds one KPI to one goal, on every project or company:
- at least / at most: the last complete month for a flow, the load's own date for a balance;
- not rising: the last four month ends, three rises running;
- no line: the KPI's own records (a control put it under review on this load).
By counterparty or account the signal sits on the company and fires when any of them is past the line."""

from __future__ import annotations

from collections.abc import Mapping

from app import db
from app.db import all_rows, one
from app.lenses import Reader, Window, month_end, resolve_windows
from app.modules.figures import service as figures
from app.semantic_model import measure_states, resolve_period

from .catalogue import CHECKS, SOURCE_LENS
from .words import month_word, plain

MEMBERS = {"counterparty": ("customer", "vendor", "counterparty"), "account": ("bank_account", "account_name")}
MEMBER_WORD = {"customer": "a customer", "vendor": "a vendor", "counterparty": "a counterparty",
               "bank_account": "an account", "account_name": "an account"}
FAR_OFF = 0.15      # this share past its line, a figure is at the highest severity
SERIES = 6
SEVERITY = {"info": 1, "watch": 2, "high": 3}
GROUP_WORD = "The group’s"
MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def layer_of(model, kpi: str, slice_: str) -> tuple[list[str], str | None] | None:
    """(the place's dimensions, the member dimension) a lens on this KPI is cut by, or None when the KPI is not kept so."""
    has = set(model.measure_dimensions(kpi))
    if slice_ in MEMBERS:
        member = next((d for d in MEMBERS[slice_] if d in has), None)
        return (["business"], member) if member and "business" in has else None
    if slice_ == "project":
        return (["business", "project"], None) if {"business", "project"} <= has else None
    return (["business"], None) if "business" in has else None


def window_for(measure: Mapping, as_of) -> Window:
    if measure["kind"] == "flow":
        return resolve_windows({"complete_months": 1}, as_of)[0]
    if measure["kind"] == "projection":
        start, end = resolve_period("year_to_date", as_of)
        return Window(None, start, end, None)
    return Window(None, None, None, None)


def history(pub, kpi: str, slice_: str) -> list[float]:
    """The KPI on a place at the last six month ends (or loads, when it keeps no months), oldest first."""
    try:
        _, page, _ = figures.locate(pub, slice_)
        values = figures.trend(pub, kpi, page, SERIES + 1)
    except Exception:  # noqa: BLE001 - a signal stands without its history
        return []
    kind = figures._model(pub).measures[kpi]["kind"]
    if kind == "flow" and month_end(pub["as_of"]) != pub["as_of"]:
        values = values[:-1]            # the running month is not a month yet
    return [float(v) for v in values if v is not None][-SERIES:]


def series_labels(kpi: str, measure: str | None, n: int, pub: Mapping, loads: list[Mapping]) -> list[str]:
    """What each point of a signal's series is: its month ("Oct"), or its load ("17 Nov") when it is counted by load."""
    held = figures._model(pub).measures[kpi]
    monthly = held["kind"] in ("flow", "series") or held.get("month_end")
    if measure or not monthly:
        return [f"{p['as_of']:%-d %b}" for p in loads if p["as_of"] <= pub["as_of"]][-n:]
    last = pub["as_of"].year * 12 + pub["as_of"].month - 1
    if held["kind"] == "flow" and month_end(pub["as_of"]) != pub["as_of"]:
        last -= 1
    return [MONTHS[(last - i) % 12] for i in reversed(range(n))]


def month_ends(reader: Reader, model, kpi: str, dimensions: list[str]) -> dict[tuple, list[float]]:
    """{place: its last four month ends, oldest first}; by load when the KPI keeps no months."""
    pub, measure = reader.pub, model.measures[kpi]
    monthly = kpi if measure["kind"] in ("flow", "series") else measure.get("month_end")
    out: dict[tuple, dict] = {}
    if monthly in model.measures:
        last = window_for({"kind": "flow"}, pub["as_of"])
        start, _ = resolve_period("last_12_months", pub["as_of"])
        data = reader.grouped(monthly, Window(None, start, last.date_to, None), [*dimensions, "month"])
        for (*place, month), value in data.items():
            out.setdefault(tuple(place), {})[str(month)] = value
    else:
        for earlier in db.publications():
            if earlier["as_of"] > pub["as_of"]:
                continue
            for place, value in Reader(earlier, model).grouped(kpi, Window(None, None, None, None), dimensions).items():
                out.setdefault(place, {})[str(earlier["as_of"])] = value
    return {place: [values[k] for k in sorted(values)][-4:] for place, values in out.items() if None not in place}


def past(goal: Mapping, value) -> bool:
    if value is None:
        return False
    return float(value) < goal["value"] if goal["op"] == "min" else float(value) > goal["value"]


def severity_of(kind: str, goal: Mapping, value: float) -> int:
    if kind == "opportunity":
        return 1
    line = float(goal["value"])
    return 3 if abs(float(value) - line) >= FAR_OFF * max(abs(line), 1.0) else 2


def app_lens(pub, model, lens: Mapping) -> list[dict]:
    """What a lens made in the app finds on this load."""
    kpi, goal = lens["kpi"], lens["goal"]
    measure, label = model.measures[kpi], model.measures[kpi]["label"]
    base = {"kpi": kpi, "measures": [kpi], "about": "figure", "month": None, "objective": goal.get("value"),
            "measure": None, "finding_id": None}
    if goal["op"] == "none":
        state = measure_states(pub).get(kpi) or {}
        if state.get("state") != "under_review":
            return []
        return [{**base, "key": "records", "slice": "Group", "place": None, "value": None, "severity": 2, "about": "source",
                 "series": [], "headline": plain(f"{label} is under review on this load")}]
    layer = layer_of(model, kpi, lens["slice"])
    if layer is None:
        return []
    places, member = layer
    reader, out = Reader(pub, model), []
    if goal["op"] == "norise":
        for place, values in month_ends(reader, model, kpi, places).items():
            if len(values) == 4 and None not in values and values[0] < values[1] < values[2] < values[3]:
                out.append((place, values[-1], 2, "{slice} {label} rising three months running"))
    else:
        window = window_for(measure, pub["as_of"])
        worst: dict[tuple, float] = {}
        for key, value in reader.grouped(kpi, window, [*places, *([member] if member else [])]).items():
            place = key[:len(places)]
            if None in place or not past(goal, value):
                continue
            held = worst.get(place)
            worst[place] = value if held is None else (min if goal["op"] == "min" else max)(held, value)
        side = "below" if goal["op"] == "min" else "above"
        words = f"{{slice}}: {MEMBER_WORD[member]} {side} the objective on {{label}}" if member \
            else f"{{slice}} {{label}} {side} the objective"
        out = [(place, value, severity_of(lens["kind"], goal, value), words) for place, value in worst.items()]
    found = []
    for place, value, severity, words in out:
        name = str(place[-1])
        found.append({**base, "key": "|".join(map(str, place)), "slice": name,
                      "place": dict(zip(places, place, strict=True)), "value": float(value), "severity": severity,
                      "series": [] if member else history(pub, kpi, name),
                      "headline": plain(words.format(slice=name, label=label))})
    return found


def shipped_lens(pub, model, lens_id: str) -> list[dict] | None:
    """What a shipped lens found on this load, from its finished run; None when the run did not finish."""
    if lens_id == SOURCE_LENS:
        return source_changes(pub, model)
    run = one("""SELECT id FROM ops.lens_runs WHERE lens_id=:l AND publication_id=:p AND status='succeeded'""",
              {"l": lens_id, "p": pub["id"]})
    if run is None:
        return None
    rows = all_rows("""SELECT f.*, s.value AS now_value, s.severity AS now_severity FROM ops.lens_signals s
                       JOIN app.findings f ON f.fingerprint=s.fingerprint
                       WHERE s.run_id=:r AND s.kept""", {"r": run["id"]})
    out = []
    for r in rows:
        check, evidence = CHECKS.get(r["check_id"], {}), r["evidence"] or {}
        kpi = check.get("kpi") or evidence.get("measure") or r["measures"][0]
        place = dict(r["slice"] or {})
        name = place.get("project") or place.get("entity") or place.get("business") or "Group"
        words = check.get("words") or "{slice}: " + r["check_id"].replace("_", " ")
        month = month_word(r["window_key"])
        unit = check.get("measure")
        series = history(pub, kpi, name) if not unit else [
            float(x["value"]) for x in all_rows(
                """SELECT s.value FROM ops.lens_signals s JOIN ops.lens_runs l ON l.id=s.run_id
                   WHERE s.fingerprint=:f AND l.as_of<=:a AND s.value IS NOT NULL ORDER BY l.as_of""",
                {"f": r["fingerprint"], "a": pub["as_of"]})][-SERIES:]
        headline = words.format(slice=GROUP_WORD if name == "Group" else name, measure=model.measures[kpi]["label"])
        out.append({"key": r["fingerprint"], "slice": name, "place": place or None, "kpi": kpi,
                    "measures": list(r["measures"]), "value": None if r["now_value"] is None else float(r["now_value"]),
                    "objective": check.get("objective"), "severity": SEVERITY[r["now_severity"] or r["severity"]],
                    "about": "figure", "measure": unit, "month": r["window_key"], "series": series,
                    "finding_id": str(r["id"]), "grown": r["status"] == "open",
                    "headline": plain(headline) + (f", {month}" if month else "")})
    return out


def source_changes(pub, model) -> list[dict]:
    """New values and columns this load brought, still waiting for a meaning."""
    out = []
    for r in all_rows("SELECT * FROM ops.watch_items WHERE batch_id=:b AND status='open' ORDER BY id",
                      {"b": pub["batch_id"]}):
        measures = [m for m in r["measures"] or [] if m in model.measures]
        kpi = measures[0] if measures else "AP_OPEN" if r["subject"].startswith("ap_") else "AR_OPEN"
        table, _, column = r["subject"].partition(".")
        detail = r["detail"] or ""
        named = detail.split('"')[1] if detail.count('"') >= 2 else None
        what = f"New value “{named}” in" if r["kind"] == "new_value" and named else \
            "New column in" if r["kind"] == "new_column" else "A change in"
        out.append({"key": f"{r['kind']}:{r['subject']}:{named or ''}", "slice": "Group", "place": None, "kpi": kpi,
                    "measures": measures or [kpi], "value": None, "objective": None, "severity": 2, "about": "source",
                    "measure": None, "month": None, "series": [], "finding_id": None,
                    "headline": plain(f"{what} {table.replace('_', ' ')}, {column.replace('_', ' ')}")})
    return out
