"""What is around a figure: searched in Brain as the viewer, and nothing listed that they could not open."""

import json

from tests.evidence.conftest import record
from tests.lens.conftest import COLLECTIONS, TOWER

SECRET = "Settlement letter to the escrow bank"


def test_the_context_lists_what_the_viewer_may_open_and_only_counts_the_rest(ev):
    ev.brain.context = [record("meeting", "mtg-1", "Collections review"), record("mail", "mail-9", SECRET, {"hana"}),
                        record("whatsapp", "wa-9", "Site group", {"hana"}), record("task", "tsk-other", "Call the buyers", {"yousef"})]
    params = {"kpi": COLLECTIONS, "slice": TOWER}
    hers = ev.get_all("hana", params)
    assert {i["title"] for i in hers["items"]} == {"Collections review", SECRET, "Site group"} and hers["hiddenCount"] == 1
    answer = ev.ask("rania", "GET", "/evidence/context", params=params, expect=200)
    assert [i["id"] for i in answer.json()["items"]] == ["mtg-1"] and answer.json()["hiddenCount"] == 3
    for words in (SECRET, "mail-9", "whatsapp", "Call the buyers"):
        assert words not in answer.text
    called = ev.brain.calls_to("context_search")[-1]
    assert called["acting"] == "rania" and called["query"].project_ids == ("prj-trt",) and called["query"].period


def test_a_figure_outside_somebodys_access_has_no_context(ev):
    ev.brain.context = [record("meeting", "mtg-1", "Collections review")]
    ev.ask("yousef", "GET", "/evidence/context", params={"kpi": COLLECTIONS, "slice": TOWER}, expect=403)
    ev.ask("hana", "GET", "/evidence/context", params={"kpi": "FREE_CASH"}, expect=403)
    assert ev.brain.calls_to("context_search") == []


def test_brain_being_away_is_said_and_is_not_an_empty_answer(ev):
    ev.brain.down = True
    found = ev.get_all("hana", {"kpi": COLLECTIONS, "slice": TOWER})
    assert found["read"] is False and found["items"] == [] and found["hiddenCount"] == 0


def test_a_counterparty_and_dates_narrow_it(ev):
    ev.get_all("rania", {"kpi": COLLECTIONS, "slice": TOWER, "counterparty": "Al Noor", "from": "2026-10-01", "to": "2026-10-31"})
    query = ev.brain.calls_to("context_search")[-1]["query"]
    assert query.counterparty == "Al Noor" and [d.isoformat() for d in query.period] == ["2026-10-01", "2026-10-31"]
    ev.ask("rania", "GET", "/evidence/context", params={"kpi": COLLECTIONS, "from": "2026-10-01"}, expect=422)


def test_a_case_shows_around_its_figure_to_those_who_may_open_it(ev):
    """Hana sees the figure and has no part in this task: she learns there is something more, and not what."""
    made = ev.raised(who="rania")
    ev.done(made["id"])
    case = ev.case_of("rania", made["id"])["id"]
    path = "/evidence/figure"
    params = {"kpi": COLLECTIONS, "slice": TOWER}
    mine = ev.ask("rania", "GET", path, params=params, expect=200).json()
    assert case in [i["id"] for i in mine["around"] if i["kind"] == "case"]
    theirs = ev.ask("hana", "GET", path, params=params, expect=200)
    assert case not in theirs.text and theirs.json()["hiddenCount"] == mine["hiddenCount"] + 1


def test_every_search_of_a_case_asks_as_its_reader(ev):
    task = ev.plain_task()
    ev.describe(task)
    ev.brain.context = [record("mail", "mail-1", "Collections report")]
    ev.done(task)
    case = ev.case_of("hana", task)["id"]
    ev.brain.calls.clear()
    ev.get("layla", f"/cases/{case}")
    assert {c["acting"] for c in ev.brain.calls_to("context_search")} == {"layla"}
    assert json.dumps(ev.get("layla", f"/cases/{case}")["artifacts"]).count("mail-1") == 1      # its own link only
