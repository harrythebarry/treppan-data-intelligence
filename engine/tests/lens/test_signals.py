"""A signal's life over the three loads: found by the shipped lenses, carried by `follow`, moved by people."""

from datetime import UTC, datetime, timedelta

import pytest

from app.db import all_rows, engine, one
from app.modules.lens import follow, signals
from app.platform.outbox import has_figure
from tests.conftest import SOURCES
from tests.lens.conftest import TOWER, outbox
from tests.test_lenses import drain


def test_the_planted_signal_is_new_then_escalated_then_waits_for_two_quiet_loads(desk):
    desk.activate(1)
    first = desk.signal("rania")
    assert first["state"] == "new" and first["severity"] == 3 and first["loads"] == 1
    assert first["headline"] == "Treppan Tower collections below plan, October" and first["owner"] == "hana"
    assert first["objective"] == 90 and first["series"][-1] < 75
    assert first["history"] == [] and outbox("signal.%") == []         # seen at once, told when a second load agrees

    desk.activate(2)
    second = desk.signal("rania")
    assert second["id"] == first["id"] and second["loads"] == 2
    assert second["state"] == "escalated"                              # the loads are ten days apart, the lens waits seven
    assert [e["action"] for e in second["history"]] == ["escalated"]
    assert {r["recipients"][0] for r in outbox("signal.escalated") if r["object"]["id"] == first["id"]} == {"hana"}
    # The project's lead is in the lens's audience; her role does not receive signals, so she is not told.

    desk.activate(3)
    third = desk.signal("rania")
    assert third["state"] == "escalated" and third["clearing"] is True  # one quiet load is not enough
    with engine().begin() as conn:
        lens = conn.exec_driver_sql("SELECT * FROM di.lens_lenses WHERE id='collections_watch'").mappings().one()
        later = dict(desk.loads[2], id="00000000-0000-0000-0000-00000000000a", as_of=desk.loads[2]["as_of"] + timedelta(days=7))
        signals.advance(conn, lens, later, [], lambda o: None)
    closed = desk.signal("rania")
    assert closed["state"] == "resolved" and closed["history"][-1]["action"] == "resolved"


def test_a_load_is_followed_once_and_an_older_one_changes_nothing(desk):
    desk.activate(1)
    desk.activate(2)
    before = all_rows("SELECT id, state, loads, last_publication_id FROM di.lens_signals ORDER BY id")
    told = len(outbox())
    for again in (desk.loads[1], desk.loads[0]):
        desk.client.post(f"/api/v1/loads/{again['id']}/activate", headers=SOURCES)
        drain()
        follow.due()
        drain()
        assert follow.due() is None
    assert all_rows("SELECT id, state, loads, last_publication_id FROM di.lens_signals ORDER BY id") == before
    assert len(outbox()) == told


def test_the_follow_up_waits_for_every_lens_run_and_ignores_a_lens_that_failed(desk):
    desk.activate(1)
    pub = desk.loads[1]
    desk.client.post(f"/api/v1/loads/{pub['id']}/activate", headers=SOURCES)
    assert follow.due() is None                                        # the lens runs are still queued
    with engine().begin() as conn:
        conn.exec_driver_sql("UPDATE ops.jobs SET status='failed' WHERE status='queued' "
                             "AND payload->>'lens_id'='collections_watch'")
    drain()
    assert follow.due()
    drain()
    kept = one("SELECT * FROM di.lens_signals WHERE lens_id='collections_watch' AND slice=:s AND month='2026-10'", {"s": TOWER})
    assert kept["loads"] == 1 and kept["quiet_publication_id"] is None  # not finding out is not finding nothing
    assert one("SELECT count(*) AS n FROM di.lens_signals WHERE lens_id<>'collections_watch' AND loads=2")["n"] > 0


def test_the_load_is_followed_by_a_job_that_shows_no_figure(desk):
    desk.activate(1)
    job = one("SELECT * FROM ops.jobs WHERE kind='lens_follow'")
    assert job["status"] == "succeeded" and job["user_id"] == "system:schedule"
    assert set(job["result"]) <= {"status", "signals", "tasks", "alerts", "told", "model_usage", "type"}


def test_people_move_a_signal_only_as_its_life_allows(desk):
    desk.activate(1)
    s = desk.signal("hana")
    path = f"/signals/{s['id']}"
    assert desk.post("hana", f"{path}:dismiss", {"reason": " "}, expect=422)["code"] == "needs_reason"
    assert desk.post("hana", f"{path}:reopen", expect=422)["code"] == "invalid"
    assert desk.post("hana", f"{path}:acknowledge")["state"] == "acknowledged"
    past = (datetime.now(UTC) - timedelta(days=1)).isoformat()
    assert desk.post("hana", f"{path}:snooze", {"until": past}, expect=422)["code"] == "invalid"
    snoozed = desk.post("hana", f"{path}:snooze", {"until": (datetime.now(UTC) + timedelta(days=2)).isoformat()})
    assert snoozed["state"] == "snoozed" and snoozed["snoozedUntil"]
    assert desk.post("hana", f"{path}:reopen")["state"] == "new"
    gone = desk.post("hana", f"{path}:dismiss", {"reason": "A known event"})
    assert gone["state"] == "dismissed" and gone["dismissedReason"] == "A known event"
    assert [e["action"] for e in gone["history"]] == ["acknowledged", "snoozed", "reopened", "dismissed"]
    assert all(e["by"] == "hana" for e in gone["history"])
    # The morning brief reads the engine's own findings: what was decided holds there too.
    assert one("""SELECT f.status FROM app.findings f JOIN di.lens_signals s ON s.finding_id=f.id
                  WHERE s.id::text=:i""", {"i": s["id"]})["status"] == "dismissed"
    assert s["id"] not in [x["id"] for x in desk.get("hana", "/signals", state="open")]
    desk.activate(2)
    assert desk.signal("hana")["state"] == "dismissed"                 # found again, no worse: it stays dismissed


def test_a_snooze_ends_on_the_clock(desk):
    desk.activate(1)
    s = desk.signal("hana")
    desk.post("hana", f"/signals/{s['id']}:snooze", {"until": (datetime.now(UTC) + timedelta(days=1)).isoformat()})
    assert follow.snoozes() == 0
    with engine().begin() as conn:
        conn.exec_driver_sql("UPDATE di.lens_signals SET snoozed_until=now()-interval '1 minute' WHERE state='snoozed'")
    assert desk.signal("hana")["state"] == "new"                       # at once, before the clock
    assert follow.snoozes() == 1
    assert [e["action"] for e in desk.signal("hana")["history"]] == ["snoozed", "reopened"]


def test_a_signal_is_read_only_where_its_figures_are_open(desk):
    desk.activate(1)
    tower = desk.signal("rania")
    hana = desk.get("hana", "/signals")                                # receivables, at Development
    assert tower["id"] in [s["id"] for s in hana]
    assert {s["kpi"] for s in hana} <= {"COLLECTIONS_VS_PLAN", "AR_OVERDUE_90", "AR_OPEN"}
    assert {s["kpi"] for s in desk.get("rania", "/signals")} > {s["kpi"] for s in hana}
    for who in ("karim", "layla", "yousef"):                           # no Data Lens in their roles
        desk.ask(who, "GET", "/signals", expect=403)
        desk.ask(who, "GET", f"/signals/{tower['id']}", expect=403)
    cash = next(s for s in desk.get("rania", "/signals") if s["kpi"] == "FREE_CASH")
    desk.ask("hana", "GET", f"/signals/{cash['id']}", expect=404)
    desk.ask("hana", "POST", f"/signals/{cash['id']}:acknowledge", expect=404)


def test_a_department_head_with_the_lens_sees_only_the_departments_signals(desk, access_hooks):  # noqa: F811
    from app.platform.people import actor_for_person

    desk.activate(1)
    rania = actor_for_person("rania")
    with engine().begin() as conn:
        access_hooks.update_grants(conn, rania, "hod", {"levels": {"receivables": "view"}, "parts": {"lens": True}}, "A test")
    seen = desk.get("karim", "/signals")
    assert desk.signal("karim")["slice"] == TOWER
    projects = {r["name"] for r in all_rows("""SELECT slice AS name FROM di.lens_signals""")}
    assert {s["slice"] for s in seen} < projects and all(s["kpi"] != "FREE_CASH" for s in seen)
    group_wide = {r["id"] for r in all_rows("SELECT id::text AS id FROM di.lens_signals WHERE place='null'::jsonb "
                                            "AND about='figure'")}
    assert not group_wide & {s["id"] for s in seen}


def test_new_source_values_are_signals_for_whoever_reads_the_figure(desk):
    desk.activate(3)
    found = {s["headline"]: s for s in desk.get("rania", "/signals", lens="source_changes")}
    assert any("“Disputed”" in h for h in found) and any(h.startswith("New column in") for h in found)
    assert all(s["about"] == "source" and "series" not in s for s in found.values())
    assert [s["kpi"] for s in desk.get("hana", "/signals", lens="source_changes")] == ["AR_OPEN"]


def test_no_words_of_a_signal_or_of_its_news_hold_a_figure(desk):
    for n in (1, 2, 3):
        desk.activate(n)
    rows = all_rows("SELECT headline FROM di.lens_signals")
    assert rows and not [r for r in rows if has_figure(r["headline"])]
    assert outbox() and not [r for r in outbox() if has_figure(r["text"])]


@pytest.mark.parametrize("words,said", [
    ("Receivables over 90 days", "Receivables over ninety days"), ("Payable within 30 days", "Payable within thirty days"),
    ("Tower 2", "Tower two"), ("Up 4.5% to AED 12,000", "Up to"), ("No digits", "No digits")])
def test_words_are_spelled_out_or_lose_their_figure(words, said):
    from app.modules.lens.words import plain

    assert plain(words) == said


def test_every_point_of_a_signals_series_says_its_month_or_its_load(desk):
    desk.activate(3)
    shown = [s for s in desk.get("rania", "/signals") if s.get("series")]
    assert shown and all(len(s["seriesLabels"]) == len(s["series"]) for s in shown)
    collected = next(s for s in shown if s["kpi"] == "COLLECTIONS_VS_PLAN")
    assert collected["seriesLabels"][-2:] == ["Sep", "Oct"]        # the load is mid November: October is the last whole month


def test_the_week_lists_every_signal_the_last_loads_opened_not_only_the_newest_ones(desk):
    desk.activate(1)
    opened = {s["id"] for s in desk.get("rania", "/signals")}
    desk.activate(2)
    week = desk.get("rania", "/signals/monday")
    moved = {m["signal"]: m["change"] for m in week["moved"]}
    assert opened and opened <= set(moved)                 # seen first on the load before the active one, still this week
    assert moved[desk.signal("rania")["id"]] == "escalated"
    assert {s["id"] for s in week["signals"]} <= {s["id"] for s in desk.get("rania", "/signals")}
    desk.ask("layla", "GET", "/signals/monday", expect=403)     # her role receives no signals
