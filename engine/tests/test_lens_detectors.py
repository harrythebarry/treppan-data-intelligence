"""Lens detectors, figure arithmetic, finding location and the finding lifecycle: pure
functions, no database."""

from datetime import date

import pytest

from app.lens_detectors import (
    ExpressionError,
    change,
    evaluate,
    mix,
    names_in,
    restated,
    threshold,
)
from app.lenses import lens_terms, locate, plan_findings, resolve_windows, score, surfaced

BANDS = [{"lt": 75, "severity": "high"}, {"lt": 90, "severity": "watch"}]


# -- detectors

@pytest.mark.parametrize("value, severity", [
    (74.9, "high"), (75, "watch"), (89.99, "watch"), (90, None), (None, None)])
def test_threshold_takes_the_first_band_that_holds(value, severity):
    band = threshold(value, BANDS)
    assert (band or {}).get("severity") == severity


def test_threshold_bands_compare_strictly_or_not_as_written():
    assert threshold(0, [{"gt": 0}]) is None
    assert threshold(0, [{"ge": 0}]) == {"ge": 0}
    assert threshold(1.25, [{"le": 1.25}]) == {"le": 1.25}


@pytest.mark.parametrize("value, previous, rule, fired", [
    (0.8, 1.0, {"falls_by": 0.2}, True),
    (0.81, 1.0, {"falls_by": 0.2}, False),
    (1.2, 1.0, {"rises_by": 0.2}, True),
    (90, 100, {"falls_by_pct": 10}, True),
    (91, 100, {"falls_by_pct": 10}, False),
    (110, 100, {"rises_by_pct": 10}, True),
    (5, 0, {"rises_by_pct": 10}, False),
    (None, 1.0, {"falls_by": 0.2}, False),
])
def test_change_rules(value, previous, rule, fired):
    assert change(value, previous, rule) is fired


def test_mix_moves_in_percentage_points():
    fired, now, before = mix(30, 100, 20, 100, {"rises_by_pp": 5})
    assert fired and now == 30 and before == 20
    assert mix(24, 100, 20, 100, {"rises_by_pp": 5})[0] is False
    assert mix(10, 100, 20, 100, {"falls_by_pp": 5})[0] is True
    assert mix(10, 0, 20, 100, {"rises_by_pp": 5}) == (False, None, 20)


def test_restatement_tolerance_is_a_share_of_the_earlier_figure_and_one_aed():
    assert restated(1_005_000, 1_000_000, 0.5) is False      # exactly 0.5%
    assert restated(1_005_001, 1_000_000, 0.5) is True
    assert restated(0.5, 0, 0.5) is False                    # under 1 AED
    assert restated(2, 0, 0.5) is True
    assert restated(None, 400_000, 0.5) is True


# -- expressions

def test_expressions_do_arithmetic_and_max_min():
    values = {"free_cash": 100.0, "net_need": 80.0}
    assert evaluate("free_cash / net_need", values) == 1.25
    assert evaluate("free_cash - 1.25 * max(net_need, 0)", values) == 0.0
    assert evaluate("free_cash - 1.25 * max(net_need, 0)", {"free_cash": 100.0,
                                                             "net_need": -50.0}) == 100.0
    assert evaluate("-(free_cash - net_need)", values) == -20.0
    assert names_in("free_cash - 1.25 * max(net_need, 0)") == {"free_cash", "net_need"}


def test_division_by_zero_or_a_negative_need_has_no_value():
    assert evaluate("a / b", {"a": 1.0, "b": 0.0}) is None
    assert evaluate("a / b", {"a": 1.0, "b": -2.0}) is None
    assert evaluate("a + b", {"a": 1.0, "b": None}) is None


@pytest.mark.parametrize("expression", [
    "__import__('os')", "a.b", "a ** 2", "a % 2", "a if b else c", "[a]", "'text'",
    "abs(a)", "max(a)", "a and b", "lambda: 1", "a[0]"])
def test_only_numbers_names_and_arithmetic_are_allowed(expression):
    with pytest.raises(ExpressionError):
        evaluate(expression, {"a": 1.0, "b": 1.0, "c": 1.0})


# -- windows

def test_complete_months_end_at_the_load_when_it_is_a_month_end():
    keys = [w.key for w in resolve_windows({"complete_months": 3}, date(2026, 10, 31))]
    assert keys == ["2026-08", "2026-09", "2026-10"]
    keys = [w.key for w in resolve_windows({"complete_months": 3}, date(2026, 11, 17))]
    assert keys == ["2026-08", "2026-09", "2026-10"]
    october = resolve_windows({"complete_months": 1}, date(2026, 11, 10))[0]
    assert (october.date_from, october.date_to) == (date(2026, 10, 1), date(2026, 10, 31))


def test_due_windows_count_from_the_load_date():
    through, = resolve_windows({"due_through_days": 91}, date(2026, 11, 17))
    assert (through.date_from, through.date_to) == (None, date(2027, 2, 16))
    between, = resolve_windows({"due_between_days": [1, 91]}, date(2026, 11, 17))
    assert (between.date_from, between.date_to) == (date(2026, 11, 18), date(2027, 2, 16))


# -- location

def signal(slice_, impact, fired=True):
    return {"check_id": "c", "window_key": "2026-10", "slice": slice_, "depth": len(slice_),
            "impact": impact, "fired": fired, "value": 0.0, "figures": {}, "context": {}}


def test_a_child_carrying_most_of_its_parent_replaces_it():
    group = signal({}, 100.0)
    business = signal({"business": "Development"}, 90.0)
    project = signal({"business": "Development", "project": "Treppan Tower"}, 70.0)
    kept = locate([group, business, project])
    assert kept == [project]
    assert project["context"]["parent"]["label"] == "Development"


def test_several_fired_children_together_replace_their_parent():
    group = signal({}, 120.0)
    business = signal({"business": "Development"}, 100.0)
    one = signal({"business": "Development", "project": "A"}, 40.0)
    two = signal({"business": "Development", "project": "B"}, 35.0)
    kept = locate([group, business, one, two])
    assert kept == [one, two]
    assert one["context"]["parent"]["label"] == "Development"


def test_a_spread_problem_stays_with_the_parent_and_lists_its_children():
    business = signal({"business": "Development"}, 100.0)
    one = signal({"business": "Development", "project": "A"}, 30.0)
    two = signal({"business": "Development", "project": "B"}, 20.0)
    quiet = signal({"business": "Development", "project": "C"}, 50.0, fired=False)
    kept = locate([business, one, two, quiet])
    assert kept == [business]
    spread = business["context"]["spread"]
    assert spread["count"] == 3 and [t["label"] for t in spread["top"]] == ["C", "A", "B"]


def test_a_parent_that_stays_folds_in_everything_fired_below_it():
    group = signal({}, 100.0)
    business = signal({"business": "Development"}, 30.0)
    project = signal({"business": "Development", "project": "A"}, 29.0)
    assert locate([group, business, project]) == [group]
    assert business["absorbed_by"] and project["absorbed_by"]


def test_a_child_under_a_quiet_parent_is_always_kept():
    group = signal({}, 10.0, fired=False)
    hidden = signal({"business": "Hospitality"}, 5.0)
    assert locate([group, hidden]) == [hidden]


# -- lifecycle

LENS = {"id": "l", "budget": 2}


def kept_signal(impact, severity="watch", trust="reconciled"):
    return {"impact": impact, "severity": severity, "trust": {"state": trust}}


def row(**values):
    base = {"id": "f1", "status": "open", "severity": "watch", "escalated": False,
            "seen_count": 1, "last_publication_id": "p1", "dismissed_impact_aed": None}
    return dict(base, **values)


def test_a_finding_opens_escalates_on_the_next_load_and_resolves_when_quiet():
    plans = plan_findings(LENS, "p1", {"fp": kept_signal(10)}, {}, None)
    assert plans["fp"]["op"] == "create" and plans["fp"]["event"] == "opened"
    plans = plan_findings(LENS, "p2", {"fp": kept_signal(8)}, {"fp": row()}, "p1")
    assert plans["fp"]["event"] == "escalated" and plans["fp"]["seen_count"] == 2
    plans = plan_findings(LENS, "p3", {}, {"fp": row(escalated=True, seen_count=2,
                                                      last_publication_id="p2")}, "p2")
    assert plans["fp"]["op"] == "resolve" and plans["fp"]["event"] == "resolved"


def test_running_the_same_load_again_changes_nothing_that_counts():
    plans = plan_findings(LENS, "p1", {"fp": kept_signal(10)}, {"fp": row()}, None)
    assert plans["fp"]["event"] is None and plans["fp"]["seen_count"] == 1


def test_a_finding_seen_again_after_a_gap_is_seen_not_escalated():
    plans = plan_findings(LENS, "p3", {"fp": kept_signal(10)}, {"fp": row()}, "p2")
    assert plans["fp"]["event"] == "seen"


def test_a_rise_in_severity_escalates():
    plans = plan_findings(LENS, "p3", {"fp": kept_signal(10, "high")},
                          {"fp": row(escalated=True)}, "p2")
    assert plans["fp"]["event"] == "escalated"
    assert plans["fp"]["detail"]["severity_to"] == "high"


def test_a_dismissed_finding_reopens_only_when_it_grows_past_half_again():
    dismissed = {"fp": row(status="dismissed", dismissed_impact_aed=100)}
    quiet = plan_findings(LENS, "p2", {"fp": kept_signal(140)}, dismissed, "p1")
    assert quiet["fp"]["status"] == "dismissed" and quiet["fp"]["event"] == "seen"
    worse = plan_findings(LENS, "p2", {"fp": kept_signal(160)}, dismissed, "p1")
    assert worse["fp"]["status"] == "open" and worse["fp"]["event"] == "reopened"
    assert worse["fp"]["detail"]["reason"] == "worse since dismissed"


def test_a_dismissed_finding_that_goes_quiet_stays_dismissed():
    plans = plan_findings(LENS, "p2", {}, {"fp": row(status="dismissed")}, "p1")
    assert "fp" not in plans


def test_a_resolved_finding_that_fires_again_reopens():
    plans = plan_findings(LENS, "p3", {"fp": kept_signal(5)},
                          {"fp": row(status="resolved", last_publication_id="p1")}, "p2")
    assert plans["fp"]["status"] == "open" and plans["fp"]["event"] == "reopened"


def test_the_budget_keeps_the_largest_scores_and_weighs_trust():
    kept = {"big": kept_signal(100), "reviewed": kept_signal(150, trust="under_review"),
            "small": kept_signal(10)}
    plans = plan_findings(LENS, "p1", kept, {}, None)
    assert score(kept["reviewed"], "new") == 75
    assert surfaced(LENS, kept, plans) == ["big", "reviewed"]


# -- narration

def test_the_lens_own_words_with_digits_may_be_copied():
    lens = {"title": "Liquidity runway",
            "objective": "Free cash covers the next 13 weeks of committed outflows."}
    terms = lens_terms(lens, {"title": "Collected below 90% of plan",
                              "headline": "{slice}: above the 13-week need plus a 25% buffer"})
    assert {"13 weeks", "13 week", "13-week", "90% of", "25% buffer"} <= set(terms)
