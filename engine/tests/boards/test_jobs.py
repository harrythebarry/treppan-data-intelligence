"""What runs in the worker: a board from a sentence, shaping, export and scheduled sending. The model is a stand-in; no
call leaves the machine."""

import os
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

import pytest
from sqlalchemy import text

from app.db import engine
from app.jobs import claim
from app.worker import handle
from tests.access.conftest import as_brain
from tests.boards.conftest import D
from tests.fakes import FakeModels

ENGINE = Path(__file__).resolve().parents[2]


def work(model=None):
    job = claim()
    handle(job, model or FakeModels())
    return job


def design(who, path, body, model=None):
    asked = who.call("POST", path, json=body)
    assert asked.status_code == 202, asked.text
    job = asked.json()["job"]
    assert who.ok("GET", f"/boards/designs/{job}")["status"] == "working"
    work(model)
    return who.ok("GET", f"/boards/designs/{job}")


# -- from a sentence ---------------------------------------------------------------------------------
def test_a_sentence_becomes_a_board_of_library_tiles_and_says_what_it_left_out(person, audited):
    rania = person("rania")
    done = design(rania, "/boards:from-sentence", {"sentence": "receivables and collections, projects below 90%"})
    assert done["status"] == "ready", done
    b = done["board"]
    assert b["title"] == "Receivables and collections, projects" and b["owner"] == "rania"
    assert b["description"] == "Built from: “receivables and collections, projects”"
    placed = [t["widget"] for t in b["pages"][0]["widgets"]]
    assert placed[:2] == ["w-ar-open", "w-ar-overdue"] and len(placed) == 4
    assert any("Cash by vendor" in n for n in done["notes"]) and any("Headcount" in n for n in done["notes"])
    for t in b["pages"][0]["widgets"]:
        assert rania.ok("GET", f"/widgets/{t['widget']}/data")["kind"]
    assert "board.designed" in audited(b["id"])


def test_what_the_designer_drew_is_not_kept(person):
    design(person("rania"), "/boards:from-sentence", {"sentence": "receivables"})
    with engine().connect() as conn:
        kept = conn.execute(text("SELECT result::text FROM ops.jobs WHERE kind='board_design'")).scalar_one()
    assert "rendered" not in kept and "narrative" not in kept and "value" not in kept


def test_a_sentence_with_nothing_to_draw_says_so_and_makes_no_board(person):
    rania = person("rania")
    done = design(rania, "/boards:from-sentence", {"sentence": "nothing we hold"})
    assert (done["status"], done["code"]) == ("failed", "invalid") and done["detail"]
    assert [b for b in rania.all("/boards") if not b.get("standard")] == []


def test_without_a_model_a_sentence_becomes_a_board_by_code_and_shaping_says_why_not(person, monkeypatch):
    from app.ai import AzureModels, ModelUnavailable

    def none(self):
        raise ModelUnavailable("not set up")

    monkeypatch.setattr(AzureModels, "require_chat", none)
    rania = person("rania")
    b = rania.board()
    made = rania.call("POST", "/boards:from-sentence", json={"sentence": "free cash, receivables overdue and the weather"})
    assert made.status_code == 201, made.text
    board = made.json()
    assert len(board["pages"][0]["widgets"]) == 2 and board["owner"] == "rania"
    assert "without a language model" in board["description"] and "weather" in board["description"]
    # A figure that is not open to the person is left out of their board, and a sentence with none open is refused.
    hana = person("hana").call("POST", "/boards:from-sentence", json={"sentence": "free cash and receivables overdue"}).json()
    assert len(hana["pages"][0]["widgets"]) == 1
    person("hana").refused("POST", "/boards:from-sentence", "out_of_scope", json={"sentence": "free cash"})
    rania.refused("POST", "/boards:from-sentence", "invalid", json={"sentence": "the weather"})
    said = rania.refused("POST", f"/boards/{b['id']}:shape", "data_unavailable",
                         json={"page": b["pages"][0]["id"], "text": "add cash"})
    assert "template" in said["detail"]
    with engine().connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM ops.jobs")).scalar() == 0


def test_somebody_elses_design_is_not_found(person):
    job = person("rania").call("POST", "/boards:from-sentence", json={"sentence": "cash"}).json()["job"]
    person("yusuf").refused("GET", f"/boards/designs/{job}", "not_found")
    person("rania").refused("GET", "/boards/designs/00000000-0000-0000-0000-000000000000", "not_found")


class Composes(FakeModels):
    """Adds a chart the library does not have, changes one tile and drops another."""

    def dashboard(self, payload):
        from app.contracts import DashboardDraft
        from app.dashboards import DashboardSpec

        page = payload["previous_revision"]
        assert page and "value" not in str(page)
        return DashboardDraft(spec=DashboardSpec.model_validate({"title": "Cash watch", "sections": [
            {"title": "Figures", "tiles": [page["sections"][0]["tiles"][0]]},
            {"title": "New", "charts": [{"title": "Top 5 suppliers", "kind": "bar", "measures": ["AP_OPEN"],
                                         "group_by": ["vendor"], "filters": {"business": "Development"},
                                         "limit": 5}]}]}))


def test_shaping_previews_first_then_applies_and_a_new_tile_opens_where_the_board_does(person):
    karim, rania, layla = person("karim"), person("rania"), person("layla")
    b = rania.board()
    path, page = f"/boards/{b['id']}", b["pages"][0]["id"]
    done = design(rania, path + ":shape", {"page": page, "text": "show our top suppliers instead"}, Composes())
    assert done["status"] == "ready", done
    kinds = {c["kind"]: c for c in done["changes"]}
    assert set(kinds) == {"add", "remove"} and kinds["remove"]["widget"] == "w-ar-open"
    made = kinds["add"]["widget"]
    assert made.startswith("bt-") and kinds["add"]["route"] == "composed"
    assert "5" not in kinds["add"]["text"]
    assert rania.ok("GET", path)["version"] == 1                         # the preview changed nothing
    karim.refused("GET", f"/widgets/{made}", "not_found")
    b = rania.ok("POST", path + ":apply", version=done["version"], json={"page": page, "changes": done["changes"]})
    assert [t["widget"] for t in b["pages"][0]["widgets"]] == ["w-free-cash", made]
    bars = rania.ok("GET", f"/widgets/{made}/data")
    assert bars["kind"] == "bar" and 0 < len(bars["rows"]) <= 5
    rania.ok("POST", path + ":publish", version=2, json={"scope": "group"})
    assert layla.ok("GET", f"/widgets/{made}")["visible"] is False       # it opens, closed to her
    layla.refused("GET", f"/widgets/{made}/data", "out_of_scope")


def test_only_the_owner_shapes(person):
    b = person("rania").board()
    person("yusuf").refused("POST", f"/boards/{b['id']}:shape", "not_found",
                            json={"page": b["pages"][0]["id"], "text": "add cash"})


# -- export ------------------------------------------------------------------------------------------------
def a_file(who, board, fmt="xlsx", **body):
    asked = who.ok("POST", f"/boards/{board['id']}:export",
                   json={"page": board["pages"][0]["id"], "format": fmt, **body})
    work()
    done = who.ok("GET", f"/boards/exports/{asked['job']}")
    assert done["status"] == "ready", done
    return who.call("GET", f"/api/v1/exports/{done['export']}/download"), done


def words(content):
    from io import BytesIO

    from openpyxl import load_workbook

    book = load_workbook(BytesIO(content))
    return "\n".join(str(c) for sheet in book for row in sheet.iter_rows(values_only=True) for c in row
                     if c is not None)


def test_a_board_from_a_template_is_exported_with_who_and_when(person, audited):
    rania = person("rania")
    t = next(t for t in rania.all("/templates") if 3 < len(t["widgets"]) < 14)
    b = rania.ok("POST", "/boards:from-template", json={"template": t["id"]})
    answer, done = a_file(rania, b)
    assert answer.status_code == 200 and len(answer.content) > 2000
    said = words(answer.content)
    assert b["title"] in said and "Exported by\nRania Aziz" in said
    assert audited(b["id"])[-1] == "board.exported"
    person("yusuf").refused("GET", f"/boards/exports/{done['job']}", "not_found")
    assert person("yusuf").call("GET", f"/api/v1/exports/{done['export']}/download").status_code == 404
    pdf, _ = a_file(rania, b, "pdf")
    assert pdf.content[:5] == b"%PDF-"


def test_an_export_is_cut_to_export_access_and_names_what_it_covers(person):
    """Hana exports receivables for her company and only views cash flows she has no level on."""
    hana = person("hana")
    b = hana.board(widgets=("w-ar-open", "w-free-cash"))
    answer, _ = a_file(hana, b)
    said = words(answer.content)
    assert "Outside your export access" in said and "Only Development" in said
    layla = person("layla")                # she views nothing in finance, so there is nothing to export
    mine = layla.board(widgets=("w-ar-open",))
    layla.refused("POST", f"/boards/{mine['id']}:export", "out_of_scope",
                  json={"page": mine["pages"][0]["id"], "format": "pdf"})


def test_a_person_who_may_only_view_exports_nothing(person):
    yusuf = person("yusuf")                # the CEO views every domain and exports none
    b = yusuf.board()
    yusuf.refused("POST", f"/boards/{b['id']}:export", "out_of_scope",
                  json={"page": b["pages"][0]["id"], "format": "pdf"})


def test_filters_and_a_tiles_own_filters_reach_the_file(person):
    rania = person("rania")
    b = rania.board(widgets=("w-ar-open",))
    b = rania.ok("POST", f"/boards/{b['id']}/pages/{b['pages'][0]['id']}/widgets",
                 json={"widget": "w-ap-open", "ownFilters": {"company": "Trading"}})
    answer, _ = a_file(rania, b, filters={"company": "Development"})
    said = words(answer.content)
    assert "Payables outstanding (Trading)" in said
    # A sheet has no headings, so each figure names the part of the page it stands in.
    assert "Sign-off\nSection" in said and "\nTiles with their own filters" in said


def test_the_worker_process_makes_the_file(client, loads):
    """The worker is another process: it must load what it needs by itself."""
    from uuid import uuid4

    key = lambda: {"Idempotency-Key": uuid4().hex}                                          # noqa: E731
    b = client.post(D + "/boards", headers=key(), json={"title": "From a process", "widgets": ["w-free-cash"]}).json()
    asked = client.post(f"{D}/boards/{b['id']}:export", headers=key(),
                        json={"page": b["pages"][0]["id"], "format": "pdf"}).json()
    sent = client.put(f"{D}/boards/{b['id']}/subscription", headers=key(), json={"cadence": "daily", "hour": 8})
    assert sent.status_code == 200
    with engine().begin() as conn:
        conn.execute(text("UPDATE di.boards_subscriptions SET next_at=now() - interval '1 minute'"))
    code = ("import app.worker as w\nfrom app.jobs import claim\nfrom app.platform.schedule import run_due\n"
            "w.prepare()\nprint(run_due()['boards.sending'])\n"
            "while (job := claim()):\n    w.handle(job)\n    print(job['kind'])\n")
    done = subprocess.run([sys.executable, "-c", code], cwd=ENGINE, capture_output=True, text=True, timeout=120,
                          env={**os.environ})
    assert done.returncode == 0, done.stderr[-2000:]
    assert done.stdout.split() == ["ran", "export", "board_send"], done.stdout + done.stderr[-1500:]
    state = client.get(f"{D}/boards/exports/{asked['job']}").json()
    assert state["status"] == "ready", state
    assert client.get(f"/api/v1/exports/{state['export']}/download").content[:5] == b"%PDF-"
    with engine().connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM di.outbox WHERE type='board.summary'")).scalar() == 1


# -- scheduled sending ----------------------------------------------------------------------------------------
def make_due():
    with engine().begin() as conn:
        conn.execute(text("UPDATE di.boards_subscriptions SET next_at=date_trunc('hour', now()) - interval '1 hour'"))


def send():
    from app.platform.schedule import _last, run_due

    _last.pop("boards.sending", None)
    assert run_due()["boards.sending"] == "ran"
    done = 0
    while job := claim():
        handle(job, FakeModels())
        done += 1
    return done


def sent():
    with engine().connect() as conn:
        return [dict(r) for r in conn.execute(text("SELECT * FROM di.outbox ORDER BY at, id")).mappings()]


@pytest.mark.parametrize("cadence, hour, weekday, after, expected", [
    ("daily", 8, None, "2026-11-17T03:00+00:00", "2026-11-17T04:00+00:00"),
    ("daily", 8, None, "2026-11-17T04:00+00:00", "2026-11-18T04:00+00:00"),
    ("weekly", 8, 0, "2026-11-17T05:00+00:00", "2026-11-23T04:00+00:00"),
    ("weekly", 8, 1, "2026-11-17T03:00+00:00", "2026-11-17T04:00+00:00"),
    ("monthly", 2, None, "2026-12-31T23:00+00:00", "2027-01-31T22:00+00:00")])
def test_the_next_sending_is_in_dubai_time(cadence, hour, weekday, after, expected):
    from app.modules.boards.sending import next_at

    assert next_at(cadence, hour, weekday, datetime.fromisoformat(after)) == datetime.fromisoformat(expected)


def test_a_subscription_sends_names_and_directions_once(person, audited):
    rania = person("rania")
    b = rania.board(widgets=("w-free-cash", "w-ar-open", "w-ap-open"))
    s = rania.ok("PUT", f"/boards/{b['id']}/subscription",
                 json={"cadence": "weekly", "weekday": 6, "hour": 7, "channels": ["app", "email"]})
    assert datetime.fromisoformat(s["nextAt"]) > datetime.now(UTC)
    assert send() == 0                                   # nothing is due yet
    make_due()
    assert send() == 1 and send() == 0
    (event,) = sent()
    assert event["recipients"] == ["rania"] and event["channels"] == ["app", "email"]
    assert event["link"] == f"/data/boards/{b['id']}" and not any(c.isdigit() for c in event["text"])
    assert " up" in event["text"] or " down" in event["text"], event["text"]
    after = rania.ok("GET", "/board-subscriptions")["items"][0]
    assert after["lastAt"] and datetime.fromisoformat(after["nextAt"]) > datetime.now(UTC)
    assert audited(s["id"]) == ["board.subscribed"]


def test_a_sending_is_read_as_the_person_it_goes_to(person):
    rania, layla = person("rania"), person("layla")
    b = rania.board()
    copy = rania.ok("POST", f"/boards/{b['id']}:publish", version=1, json={"scope": "group"})["board"]
    layla.ok("PUT", f"/boards/{copy['id']}/subscription", json={"cadence": "daily"})
    make_due()
    send()
    (event,) = sent()
    assert event["recipients"] == ["layla"]
    assert " up" not in event["text"] and " down" not in event["text"]           # she sees none of its figures


def test_sending_stops_when_the_board_is_closed_to_them_but_waits_while_brain_is_away(person, stub_brain, audited):
    rania, layla = person("rania"), person("layla")
    b = rania.board()
    copy = rania.ok("POST", f"/boards/{b['id']}:publish", version=1, json={"scope": "group"})["board"]
    s = layla.ok("PUT", f"/boards/{copy['id']}/subscription", json={"cadence": "daily"})
    rania.ok("POST", f"/boards/{copy['id']}:unpublish", version=copy["version"])
    make_due()
    send()
    assert sent() == []
    now = layla.ok("GET", "/board-subscriptions")["items"][0]
    assert now["status"] == "stopped" and now["reason"]
    assert audited(s["id"])[-1] == "board.subscription_stopped"


def test_the_weekly_brief_covers_the_boards_a_person_follows(person):
    rania = person("rania")
    b = rania.board()
    rania.ok("POST", f"/boards/{b['id']}:follow")
    s = rania.ok("PUT", "/weekly-brief/subscription", json={"hour": 7, "weekday": 0})
    assert s["kind"] == "weekly_brief" and s["cadence"] == "weekly"
    make_due()
    send()
    (event,) = sent()
    assert event["type"] == "brief.weekly" and event["text"].startswith("Your weekly brief:")
    assert event["link"] == "/data/boards"


def test_unsubscribe_undo_and_one_subscription_for_each_board(person):
    rania, hana = person("rania"), person("hana")
    b = rania.board()
    first = rania.ok("PUT", f"/boards/{b['id']}/subscription", json={"cadence": "daily"})
    again = rania.ok("PUT", f"/boards/{b['id']}/subscription", json={"cadence": "monthly"})
    assert again["id"] == first["id"] and again["version"] == 2
    hana.refused("DELETE", f"/board-subscriptions/{first['id']}", "not_found", version=2)
    rania.ok("DELETE", f"/board-subscriptions/{first['id']}", version=2)
    make_due()
    assert send() == 0
    assert rania.ok("POST", f"/board-subscriptions/{first['id']}:restore")["cadence"] == "monthly"
    hana.refused("PUT", f"/boards/{b['id']}/subscription", "not_found", json={})


def test_nothing_changes_while_previewing_a_role(person, anonymous):
    b = person("rania").board()
    for path, body in (("/boards:from-sentence", {"sentence": "cash"}),
                       (f"/boards/{b['id']}:export", {"page": b["pages"][0]["id"]}),
                       (f"/boards/{b['id']}:follow", None)):
        headers = {**as_brain("rania", "POST", D + path), "X-Data-Preview-As": "ceo", "Idempotency-Key": "p"}
        assert anonymous.post(D + path, headers=headers, json=body).status_code == 403
