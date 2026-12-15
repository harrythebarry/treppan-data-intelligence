"""Which KPI a question names. No database and no model: the words, the calendar and the catalogue's own files."""

from datetime import date

import pytest
import yaml

from app.domain import registry_model
from app.modules.ask.match import Found, Missed, match, names, vocabulary

AS_OF = date(2026, 11, 17)
PLACES = ["Development", "Hospitality", "Property Management", "Trading", "Fakhruddin Hospitality", "Treppan Tower",
          "Lake Central", "London Residences"]


@pytest.fixture(scope="module")
def measures():
    return registry_model().measures


def ask(measures, question, about=None):
    return match(question, measures, PLACES, AS_OF, about)


def test_every_kpi_with_one_value_has_words_of_its_own(measures):
    table, _, _ = vocabulary()
    single = {i for i, m in measures.items() if m["kind"] != "series"}
    assert set(table) == single


def test_every_suggested_question_names_its_own_kpi(measures):
    wrong = {id_: ask(measures, n.ask) for id_, n in names(measures).items()
             if getattr(ask(measures, n.ask), "kpi", None) != id_}
    assert not wrong


def test_every_kpi_is_found_by_its_label(measures):
    wrong = {id_: ask(measures, f"What is {measures[id_]['label']}?") for id_ in names(measures)
             if getattr(ask(measures, f"What is {measures[id_]['label']}?"), "kpi", None) != id_}
    assert not wrong


def test_the_twenty_certified_questions_name_the_kpi_place_and_period_expected(measures):
    asked = [q for q in yaml.safe_load(open("context/evaluation.yaml"))["questions"] if q.get("route") == "certified"]
    assert len(asked) == 20
    for q in asked:
        found, want = ask(measures, q["question"]), q["request"]
        assert isinstance(found, Found), (q["question"], found)
        place = (want.get("filters") or {}).get("project", ["Group"])[0]
        assert (found.kpi, found.slice, found.period) == (want["measures"][0], place, want.get("period")), q


def test_no_question_that_needs_more_than_one_figure_is_matched(measures):
    for q in yaml.safe_load(open("context/evaluation.yaml"))["questions"]:
        if q.get("route") in ("composed", "exploratory"):
            assert isinstance(ask(measures, q["question"]), Missed), q["question"]


@pytest.mark.parametrize(("question", "kpi", "place", "period", "kind"), [
    ("free cash", "FREE_CASH", "Group", None, "figure"),
    ("What's our cash at Hospitality?", "CASH_BALANCE", "Hospitality", None, "figure"),
    ("Cash at the end of Q3 2026?", "CASH_BALANCE", "Group", "2026-Q3", "figure"),
    ("What was our cash balance at the end of October?", "CASH_BALANCE", "Group", "2026-10", "figure"),
    ("What is our closing cash?", "CASH_BALANCE", "Group", None, "figure"),
    ("free closing cash last month", "FREE_CASH", "Group", "last_month", "figure"),
    ("What will cash be at the end of this month?", None, None, None, None),      # an end still to come is a forecast
    ("cash at the end of November", None, None, None, None),
    ("cash at the end of this year", None, None, None, None),
    ("revenue at the end of October", None, None, None, None),                    # a flow has no value at an end
    ("receivables outstanding at the end of October", None, None, None, None),    # kept at the load date only
    ("What was cash in October?", "CASH_BALANCE", "Group", "2026-10", "figure"),
    ("Revenue in December", "REVENUE", "Group", "2025-12", "figure"),             # the latest December that has begun
    ("Revenue for Trading last year", "REVENUE", "Trading", "2025", "figure"),
    ("revenue Q3", "REVENUE", "Group", "2026-Q3", "figure"),
    ("What is the collection rate on Tréppan Tower this quarter?", "COLLECTIONS_VS_PLAN", "Treppan Tower",
     "this_quarter", "figure"),
    ("Why did free cash fall?", "FREE_CASH", "Group", None, "why"),
    ("How has free cash changed since the last load?", "FREE_CASH", "Group", None, "change"),
    ("What does DSO mean?", "DSO", "Group", None, "definition"),
    ("How is free cash calculated?", "FREE_CASH", "Group", None, "definition"),
    ("How much do we owe suppliers?", "AP_OPEN", "Group", None, "figure"),
    ("How much do customers owe us?", "AR_OPEN", "Group", None, "figure"),
    ("receivables overdue this month", "AR_OVERDUE", "Group", None, "figure"),    # a balance stands at the load date
    ("scheduled receipts", "SCHEDULED_RECEIPTS", "Group", "next_13_weeks", "figure"),
])
def test_what_a_question_names(measures, question, kpi, place, period, kind):
    found = ask(measures, question)
    if kpi is None:
        assert isinstance(found, Missed)
    else:
        assert found == Found(kpi, place, period, kind)


@pytest.mark.parametrize(("question", "reason"), [
    ("What is our average free cash?", "breakdown"),
    ("Free cash by project", "breakdown"),
    ("Free cash excluding Hospitality", "unknown"),
    ("What is free cash not counting Hospitality?", "unknown"),
    ("What is revenue from Emaar?", "unknown"),                # a name the catalogue does not know
    ("What was free cash last week?", "unknown"),
    ("What was free cash yesterday?", "unknown"),
    ("What was free cash on 5 November?", "unknown"),
    ("Free cash at Hospitality and Trading", "several"),
    ("Revenue this quarter and last quarter", "several"),
    ("How many customers owe us?", "unknown"),                 # a count, and receivables is an amount
    ("What were receivables outstanding last quarter?", "time"),
    ("What will revenue be in 2027?", "time"),
    ("revenue since the last load", "time"),
    ("Is free cash above target?", "unknown"),
    ("cash and revenue", "several"),
    ("hello", "nothing"), ("", "nothing"),
])
def test_a_doubt_is_a_refusal_and_never_a_figure(measures, question, reason):
    found = ask(measures, question)
    assert isinstance(found, Missed) and found.reason == reason, found


def test_the_page_fills_in_what_the_question_leaves_out(measures):
    page = Found("DSO", "Treppan Tower", None)
    assert ask(measures, "Why did this change?", page) == Found("DSO", "Treppan Tower", None, "why")
    assert ask(measures, "What is free cash?", page) == Found("FREE_CASH", "Treppan Tower", None)
    assert ask(measures, "and at Hospitality?", page) == Found("DSO", "Hospitality", None)
    assert isinstance(ask(measures, "Who owes the most?", page), Missed)
    page = Found("REVENUE", "Group", "last_quarter")
    assert ask(measures, "What changed?", page).period == "last_quarter"
    assert ask(measures, "What is gross margin?", page).period is None    # the page's period was for its own figure


def test_a_page_about_a_place_lends_its_place_and_a_period_the_figure_has(measures):
    page = Found("", "Treppan Tower", "last_quarter")
    assert ask(measures, "What is our revenue?", about=page) == Found("REVENUE", "Treppan Tower", "last_quarter")
    # Receivables stand at the load date: the page's quarter was not asked for, so it is left out, not refused.
    assert ask(measures, "What are receivables outstanding?", about=page) == Found("AR_OPEN", "Treppan Tower")
    assert ask(measures, "What is the group's revenue?", about=page).slice == "Group"
    assert isinstance(ask(measures, "How does it look?", about=page), Missed)
