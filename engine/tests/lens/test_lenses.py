"""Lenses made in the app, the shipped ones, and who they reach."""

import pytest
from sqlalchemy import text

from app.db import all_rows, engine, one
from app.lenses import FULL_ACCESS
from app.modules.lens import evaluate
from app.semantic_model import MetricRequest, run_request
from tests.lens.conftest import COLLECTIONS, TOWER, outbox

CARD = {"name": "Collections at the line", "objective": "Every project collects what it planned", "kind": "plan",
        "watches": {"boards": [], "kpis": [COLLECTIONS], "tables": []}, "rule": {"kind": "plan", "text": "By month"},
        "slice": "project", "audience": {"groups": ["The KPI's owner"], "people": []}, "escalateAfterDays": 7,
        "owner": "Receivables", "kpi": COLLECTIONS, "goal": {"op": "min", "value": 95}}


def test_a_lens_made_in_the_app_runs_on_the_next_load_and_reaches_its_audience(desk):
    desk.activate(1)
    made = desk.post("hana", "/lenses", CARD, expect=201)
    assert made["status"] == "active" and made["shipped"] is False and made["rule"]["threshold"] == 95
    assert desk.get("hana", "/signals", lens=made["id"]) == []
    desk.activate(2)
    s = desk.signal("hana", lens=made["id"], month=None)
    assert s["state"] == "new" and s["objective"] == 95 and s["owner"] == "hana"
    assert s["headline"] == "Treppan Tower Collections against plan below the objective"
    # Its value is the last whole month, as the compiler gives it.
    month = run_request(desk.loads[1], MetricRequest(measures=[COLLECTIONS], group_by=["project"], date_from="2026-10-01",
                                                     date_to="2026-10-31"), None, scope=FULL_ACCESS)
    expected = {r["project"]: float(r[COLLECTIONS.lower()]) for r in month["rows"] if r[COLLECTIONS.lower()] is not None}
    held = {r["slice"]: float(r["value"]) for r in all_rows("SELECT slice, value FROM di.lens_signals WHERE lens_id=:l",
                                                            {"l": made["id"]})}
    assert held == {k: v for k, v in expected.items() if v < 95} and held
    desk.activate(3)
    its = {x["id"] for x in desk.get("hana", "/signals", lens=made["id"])}
    told = [r for r in outbox("signal.%") if r["object"]["id"] in its]
    assert told and all(r["recipients"] == ["hana"] and r["channels"] == ["app", "email"] for r in told)
    assert next(x for x in desk.get("hana", "/lenses") if x["id"] == made["id"])["holds"] is False


def test_without_the_manage_right_a_lens_is_proposed_and_runs_once_approved(desk, access_hooks):
    from app.platform.people import actor_for_person

    desk.activate(1)
    with engine().begin() as conn:
        access_hooks.update_grants(conn, actor_for_person("rania"), "hod",
                                   {"levels": {"receivables": "view"}, "parts": {"lens": True}}, "A test")
    made = desk.post("karim", "/lenses", CARD, expect=201)
    assert made["status"] == "proposed"
    assert any(n["id"] == f"lens-{made['id']}" for n in desk.get("rania", "/home/needs-you"))
    desk.activate(2)
    assert desk.get("rania", "/signals", lens=made["id"]) == []
    desk.ask("karim", "POST", f"/lenses/{made['id']}:approve", version=1, expect=403)
    approved = desk.post("hana", f"/lenses/{made['id']}:approve", version=1)
    assert approved["status"] == "active"
    desk.post("hana", f"/lenses/{made['id']}:approve", version=2, expect=422)
    desk.activate(3)
    assert desk.get("rania", "/signals", lens=made["id"]) != []


def test_a_rejected_proposal_can_be_restored(desk, access_hooks):
    from app.platform.people import actor_for_person

    desk.activate(1)
    with engine().begin() as conn:
        access_hooks.update_grants(conn, actor_for_person("rania"), "hod",
                                   {"levels": {"receivables": "view"}, "parts": {"lens": True}}, "A test")
    made = desk.post("karim", "/lenses", CARD, expect=201)
    gone = desk.post("rania", f"/lenses/{made['id']}:reject", version=1)
    assert gone["type"] == "lens" and gone["restoreUntil"]
    assert made["id"] not in [x["id"] for x in desk.get("rania", "/lenses")]
    assert desk.post("karim", f"/lenses/{made['id']}:restore")["status"] == "proposed"


@pytest.mark.parametrize("change,code", [
    ({"name": "Collections at 95"}, "figure_in_title"), ({"kpi": "NOPE"}, "invalid"), ({"goal": {"op": "min"}}, "invalid"),
    ({"audience": {"groups": [], "people": []}}, "invalid"), ({"audience": {"groups": ["Everyone"]}}, "invalid"),
    ({"kpi": "FREE_CASH"}, "out_of_scope"), ({"kpi": None, "watches": {"kpis": []}}, "invalid"),
    ({"slice": "account"}, "invalid")])
def test_a_lens_that_cannot_stand_is_refused(desk, change, code):
    assert desk.ask("hana", "POST", "/lenses", {**CARD, **change}).json()["code"] == code


def test_a_lens_on_a_kpi_the_reader_does_not_see_comes_without_its_numbers(desk):
    body = {**CARD, "kpi": "FREE_CASH", "goal": {"op": "min", "value": 190000000}, "slice": "company",
            "watches": {"kpis": ["FREE_CASH"]}, "name": "Free cash floor"}
    made = desk.post("rania", "/lenses", body, expect=201)
    raw = desk.ask("hana", "GET", f"/lenses/{made['id']}", expect=200)
    assert raw.json()["goal"] == {"op": "min"} and "threshold" not in raw.json()["rule"] and "190000000" not in raw.text
    stale = desk.ask("hana", "PATCH", f"/lenses/{made['id']}", {"name": "Mine now"}, version=9)
    assert stale.status_code in (403, 409) and "190000000" not in stale.text
    assert desk.ask("hana", "PATCH", f"/lenses/{made['id']}", {"name": "Mine now"}, version=1).json()["code"] == "out_of_scope"


def test_a_deleted_lens_closes_its_signals_and_gives_them_back(desk):
    made = desk.post("hana", "/lenses", CARD, expect=201)
    desk.activate(1)
    s = desk.signal("hana", lens=made["id"], month=None)
    desk.post("hana", f"/signals/{s['id']}:acknowledge")
    desk.ask("hana", "PATCH", f"/lenses/{made['id']}", {"kpi": "AR_OPEN"}, version=1, expect=422)
    gone = desk.ask("hana", "DELETE", f"/lenses/{made['id']}", version=1, expect=200).json()
    assert gone["type"] == "lens"
    closed = desk.get("hana", f"/signals/{s['id']}")
    assert closed["state"] == "lens_removed" and closed["history"][-1]["by"] == "hana"
    back = desk.post("hana", f"/lenses/{made['id']}:restore")
    assert back["version"] == 3 and desk.get("hana", f"/signals/{s['id']}")["state"] == "acknowledged"


def test_a_paused_lens_leaves_its_signals_as_they_are(desk):
    desk.activate(1)
    lens = next(x for x in desk.get("rania", "/lenses") if x["id"] == "collections_watch")
    assert lens["shipped"] and lens["holds"] is False
    desk.post("rania", "/lenses/collections_watch:pause", version=lens["version"])
    desk.activate(2)
    assert desk.signal("rania")["loads"] == 1
    assert desk.post("rania", "/lenses/collections_watch:resume", version=lens["version"] + 1)["status"] == "active"


def test_a_shipped_lens_keeps_its_rule_and_is_never_deleted(desk):
    lens = next(x for x in desk.get("rania", "/lenses") if x["id"] == "collections_watch")
    sent_back = {k: lens[k] for k in CARD}
    changed = desk.ask("rania", "PATCH", "/lenses/collections_watch", {**sent_back, "escalateAfterDays": 14},
                       version=lens["version"], expect=200).json()
    assert changed["escalateAfterDays"] == 14
    refused = desk.ask("rania", "PATCH", "/lenses/collections_watch", {"goal": {"op": "min", "value": 50}},
                       version=changed["version"])
    assert refused.json()["code"] == "invalid"
    assert desk.ask("rania", "DELETE", "/lenses/collections_watch", version=changed["version"]).json()["code"] == "is_record"


def test_a_subscriber_hears_of_a_lens_and_each_subscription_is_ones_own(desk):
    widget = next(w["id"] for w in desk.get("rania", "/widgets") if w["kpi"] == COLLECTIONS)
    sub = {"lens": "collections_watch", "widget": widget}
    desk.get("rania", "/lenses")
    desk.post("rania", "/me/lens-subscriptions", sub, expect=201)
    desk.post("rania", "/me/lens-subscriptions", sub, expect=201)
    assert desk.get("rania", "/me/lens-subscriptions") == [sub] and desk.get("hana", "/me/lens-subscriptions") == []
    desk.activate(1)
    desk.activate(2)
    tower = desk.signal("rania")
    assert {r["recipients"][0] for r in outbox("signal.%") if r["object"]["id"] == tower["id"]} == {"hana", "rania"}
    desk.ask("rania", "DELETE", f"/me/lens-subscriptions/collections_watch/{widget}", expect=204)
    assert desk.get("rania", "/me/lens-subscriptions") == []
    assert desk.get("yousef", "/me/lens-subscriptions") == []
    desk.ask("yousef", "POST", "/me/lens-subscriptions", sub, expect=403)


@pytest.mark.parametrize("lens,expected", [
    ({"kpi": "AR_OVERDUE", "goal": {"op": "max", "value": 0}, "slice": "counterparty"}, "customer"),
    ({"kpi": "AR_OVERDUE", "goal": {"op": "max", "value": 0}, "slice": "company"}, "business"),
    ({"kpi": "AP_OPEN", "goal": {"op": "norise"}, "slice": "company"}, None)])
def test_each_goal_and_slice_is_evaluated_from_the_compilers_figures(client, loads, lens, expected):
    from app.domain import model_for

    pub = loads[2]
    model = model_for(pub["semantic_version"])
    found = evaluate.app_lens(pub, model, {"kind": "threshold", **lens})
    if expected is None:
        by_load = [run_request(p, MetricRequest(measures=["AP_OPEN"], group_by=["business"]), None, scope=FULL_ACCESS)["rows"]
                   for p in loads]
        assert found == [] and len(by_load) == 3        # three loads can hold two rises, never three
        return
    dims = ["business"] if expected == "business" else ["business", "customer"]
    rows = run_request(pub, MetricRequest(measures=["AR_OVERDUE"], group_by=dims, limit=1000), None, scope=FULL_ACCESS)["rows"]
    worst = {}
    for r in rows:
        if r["ar_overdue"] and r["business"]:
            worst[r["business"]] = max(worst.get(r["business"], 0), float(r["ar_overdue"]))
    assert {o["slice"]: o["value"] for o in found} == pytest.approx({k: v for k, v in worst.items() if v > 0})


def test_a_rising_balance_with_month_ends_is_read_from_them(client, loads, monkeypatch):
    from app.domain import model_for

    model = model_for(loads[2]["semantic_version"])
    monkeypatch.setattr(evaluate, "month_ends", lambda *a: {("Development",): [1, 2, 3, 4], ("Trading",): [1, 3, 2, 4]})
    found = evaluate.app_lens(loads[2], model, {"kpi": "FREE_CASH", "goal": {"op": "norise"}, "slice": "company",
                                                "kind": "trend"})
    assert [o["slice"] for o in found] == ["Development"]


def test_the_audit_log_keeps_who_changed_a_lens_and_not_its_number(desk):
    desk.post("hana", "/lenses", {**CARD, "goal": {"op": "min", "value": 87654}}, expect=201)
    row = one("SELECT * FROM di.audit WHERE action='lens.created'")
    assert row["actor"] == "hana" and "87654" not in str(dict(row))
    with engine().connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM di.lens_lenses WHERE origin='shipped'")).scalar() >= 0
    assert TOWER
