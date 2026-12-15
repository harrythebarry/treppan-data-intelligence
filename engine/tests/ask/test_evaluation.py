"""The evaluation's own judgement. The run itself is never part of the tests: it asks the configured endpoint."""

import subprocess
import sys

import pytest

from scripts import evaluate as e

ONE = {"id": "Q", "question": "Cash?", "route": "certified", "request": {"measures": ["CASH_BALANCE"], "filters": {"project": "Lake Central"}}}
ASKED = {"measures": ["CASH_BALANCE"], "filters": {"project": ["Lake Central"]}}


def table(value, **more):
    return {"columns": ["cash_balance"], "rows": [{"cash_balance": value, **more}]}


def test_a_right_answer_is_right_on_every_check():
    got = e.scored(ONE, {"route": "certified", "request": ASKED}, table(10), table("10.00"))
    assert all(got[c] for c in e.CHECKS if c in got) and got["figure_ok"]


@pytest.mark.parametrize("change,check", [
    ({"route": "composed"}, "label_ok"), ({"request": {**ASKED, "measures": ["FREE_CASH"]}}, "kpi_ok"),
    ({"request": {"measures": ["CASH_BALANCE"]}}, "filters_ok"), ({"request": {**ASKED, "group_by": ["month"]}}, "breakdown_ok"),
])
def test_each_mistake_fails_its_own_check(change, check):
    got = e.scored(ONE, {"route": "certified", "request": ASKED, **change}, table(10), table(10))
    assert got[check] is False


def test_the_right_figure_for_the_wrong_kpi_is_not_a_right_answer():
    got = e.scored(ONE, {"route": "certified", "request": {**ASKED, "measures": ["FREE_CASH"]}}, table(10), table(10))
    assert not got["kpi_ok"] and not got["figure_ok"]


def test_finances_own_signed_figure_decides_where_it_is_given():
    item = {**ONE, "value": 12.5}
    assert e.scored(item, {"route": "certified", "request": ASKED, "value": "12.50"}, table(10), table(10))["figure_ok"]
    assert not e.scored(item, {"route": "certified", "request": ASKED, "value": 12.4}, table(12.5), table(12.5))["figure_ok"]


def test_an_exploratory_answer_must_be_labelled_and_hold_the_figures():
    item = {"id": "X", "question": "?", "route": "exploratory", "sql": "SELECT 1"}
    expected = {"columns": ["unit", "open"], "rows": [{"unit": "A", "open": 5}, {"unit": "B", "open": 3}]}
    other = [{"columns": ["n", "owed"], "rows": [{"n": "B", "owed": "3.00"}, {"n": "A", "owed": 5}]}]
    good = e.scored(item, {"route": "exploratory", "datasets": other}, expected, None)
    assert good["label_ok"] and good["figure_ok"]
    assert not e.scored(item, {"route": "composed", "datasets": other}, expected, None)["label_ok"]
    assert not e.scored(item, {"route": "exploratory", "datasets": [table(5)]}, expected, None)["figure_ok"]


def test_the_set_may_be_any_file_and_a_question_that_cannot_be_scored_is_refused(tmp_path):
    assert len(e.questions()) == 40
    file = tmp_path / "ours.yaml"
    many = "\n".join(f"- {{id: F{i}, question: 'Cash {i}?', route: certified, request: {{measures: [CASH_BALANCE]}}}}" for i in range(150))
    file.write_text("questions:\n" + many)
    assert len(e.questions(file)) == 150
    for bad in ("- {id: A, question: 'Cash?'}", "- {id: A, question: 'Cash?', route: certified}",
                "- {id: A, question: 'x', intent: glossary}\n- {id: A, question: 'y', intent: glossary}"):
        file.write_text("questions:\n" + bad)
        with pytest.raises(SystemExit):
            e.questions(file)


def test_importing_it_runs_nothing_and_it_refuses_to_run_in_tests():
    done = subprocess.run([sys.executable, "-c", "import scripts.evaluate, sys; print('app.ai' in sys.modules)"],
                          capture_output=True, text=True, check=True)
    assert done.stdout.strip() == "False"
    with pytest.raises(SystemExit, match="does not run in tests"):
        e.main(["--ai"])


def test_the_code_route_answers_every_certified_question_of_the_set_rightly(database, no_model):
    """No endpoint is involved: this is the certified route judged by the evaluation's own rules."""
    from app.db import publication
    from app.platform.actor import acting_as, system_actor
    from app.semantic_model import MetricRequest, run_request

    actor = system_actor("system:schedule")
    with acting_as(actor):
        pub = publication()
        for item in e.questions():
            got = e.by_code(actor, pub, item["question"])
            if item.get("route") == "certified":
                mine = run_request(pub, MetricRequest.model_validate(got["request"]))
                verdicts = e.scored(item, got, e.expected_dataset(pub, item), mine)
                assert all(verdicts[c] for c in e.CHECKS if c in verdicts), verdicts
            elif item.get("route"):
                assert got is None, (item["id"], "needs more than one figure, so code must leave it")
            else:
                assert got["route"] == item["intent"], item["id"]
