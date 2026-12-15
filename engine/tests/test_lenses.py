"""Data lenses on the three test loads: runs, finding lifecycle, trust, evidence, access,
dismissal, historical runs, running without a model, tasks and validation.

The lens files' materiality floors are set for the full ledger; the test sample is about an
eighth of its size, so these tests lower the floors (the `tuned` fixture) instead of relying
on the defaults."""

import copy
from datetime import date

import pytest
from sqlalchemy import text

from app.db import all_rows, engine, one
from app.errors import ServiceError
from app.jobs import claim
from app.worker import handle
from tests.conftest import FULL_ACCESS, SOURCES, as_persona
from tests.fakes import FakeModels

P = "/api/v1"
TRT_OCTOBER = "collections_watch:monthly_collections_below_plan:" \
              "business=Development|project=Treppan Tower:2026-10"


@pytest.fixture
def tuned(monkeypatch):
    """Floors scaled to the test sample. Collections keep a floor, so locating still means
    something; restatements keep theirs (the planted restatement is AED 400,000)."""
    import app.api.lenses
    import app.lenses

    original = app.lenses.lenses_of

    def lenses_of(model):
        lenses = copy.deepcopy(original(model))
        if "collections_watch" in lenses:
            lenses["collections_watch"]["materiality_aed"] = 100_000
            lenses["collections_watch"]["budget"] = 50
        if "cash_opportunities" in lenses:
            lenses["cash_opportunities"]["materiality_aed"] = 1
            for check in lenses["cash_opportunities"]["checks"]:
                check.pop("materiality_aed", None)
        if "liquidity_runway" in lenses:
            lenses["liquidity_runway"]["materiality_aed"] = 1
        return lenses

    monkeypatch.setattr(app.lenses, "lenses_of", lenses_of)
    monkeypatch.setattr(app.api.lenses, "lenses_of", lenses_of)
    return lenses_of


class NoModel(FakeModels):
    def require_chat(self):
        raise ServiceError("model_not_configured", "No model.", 503)


def drain(model=None):
    """Run every queued job; every lens run must succeed."""
    ran = []
    while job := claim():
        handle(job, model or FakeModels())
        ran.append(job["id"])
    failed = all_rows("""SELECT kind, error FROM ops.jobs WHERE id = ANY(:ids)
                         AND status <> 'succeeded'""", {"ids": ran})
    assert not failed, failed
    return ran


def activate(client, pub, model=None):
    assert client.post(f"{P}/loads/{pub['id']}/activate", headers=SOURCES).status_code == 200
    return drain(model)


def walk(client, loads, model=None):
    for pub in loads:
        activate(client, pub, model)


def finding(fingerprint):
    row = one("SELECT * FROM app.findings WHERE fingerprint=:f", {"f": fingerprint})
    return dict(row) if row else None


def events(fingerprint):
    return [r["kind"] for r in all_rows(
        """SELECT e.kind FROM app.finding_events e JOIN app.findings f ON f.id=e.finding_id
           WHERE f.fingerprint=:f ORDER BY e.id""", {"f": fingerprint})]


# -- runs

def test_activation_queues_one_run_per_lens_once(client, loads, tuned):
    pub = loads[0]
    client.post(f"{P}/loads/{pub['id']}/activate", headers=SOURCES)
    client.post(f"{P}/loads/{pub['id']}/activate", headers=SOURCES)
    queued = all_rows("""SELECT payload->>'lens_id' AS lens FROM ops.jobs
                         WHERE kind='lens_run' AND publication_id=:p""", {"p": pub["id"]})
    assert sorted(r["lens"] for r in queued) == ["cash_opportunities", "collections_watch",
                                                  "liquidity_runway", "restatements"]
    drain()
    client.post(f"{P}/loads/{pub['id']}/activate", headers=SOURCES)
    assert not claim()  # a finished run is not queued again
    lenses = client.get(f"{P}/lenses").json()["lenses"]
    assert all(lens["run"]["status"] == "succeeded" for lens in lenses)


# -- lifecycle (planted: Treppan Tower's October collections cross 90% on the third load)

def test_collections_finding_opens_escalates_and_resolves(client, loads, tuned):
    activate(client, loads[0])
    first = finding(TRT_OCTOBER)
    assert first and first["status"] == "open"
    assert first["slice"] == {"business": "Development", "project": "Treppan Tower"}
    assert float(first["value"]) < 75 and first["severity"] == "high"
    breakdown = first["evidence"]["explanation"]
    assert breakdown["kind"] == "breakdown" and breakdown["dimension"] == "milestone"
    assert breakdown["rows"]

    activate(client, loads[1])
    second = finding(TRT_OCTOBER)
    assert second["status"] == "open" and second["escalated"] and second["seen_count"] == 2
    assert float(second["value"]) < 90

    activate(client, loads[2])
    third = finding(TRT_OCTOBER)
    assert third["status"] == "resolved"
    assert str(third["resolved_publication_id"]) == str(loads[2]["id"])
    assert events(TRT_OCTOBER) == ["opened", "escalated", "resolved"]

    detail = client.get(f"{P}/findings/{third['id']}").json()
    assert [h["fired"] for h in detail["history"]] == [True, True, False]
    assert detail["lens_title"] == "Collections against plan"


# -- trust (planted: the payables control fails on the middle load only)

def test_liquidity_trust_follows_the_payables_control(client, loads, tuned):
    states = []
    for pub in loads:
        activate(client, pub)
        run = one("""SELECT trust FROM ops.lens_runs WHERE lens_id='liquidity_runway'
                     AND publication_id=:p""", {"p": pub["id"]})
        states.append(run["trust"])
    assert [s["state"] == "under_review" for s in states] == [False, True, False]
    assert any("Payables open items equal the control account" in r
               for r in states[1]["reasons"])


# -- opportunity with evidence (planted: a blocked VAT refund with its reason)

def test_blocked_vat_refunds_are_an_opportunity_with_their_reasons(client, loads, oracles,
                                                                   tuned):
    activate(client, loads[2])
    rows = [dict(r) for r in all_rows(
        """SELECT * FROM app.findings WHERE lens_id='cash_opportunities'
           AND check_id='blocked_vat_refunds'""")]
    assert rows and all(r["polarity"] == "opportunity" for r in rows)
    total = sum(float(r["impact_aed"]) for r in rows)
    expected = float(oracles[str(loads[2]["as_of"])].value("VAT_BLOCKED"))
    assert total == pytest.approx(expected, abs=1)
    for row in rows:
        drilled = row["evidence"]["rows"]["rows"]
        assert drilled and all(r["blocked_reason"] for r in drilled)


# -- figures (an independent oracle)

def test_liquidity_figures_match_the_oracle(client, loads, oracles, tuned):
    from datetime import timedelta

    pub = loads[2]
    activate(client, pub)
    oracle = oracles[str(pub["as_of"])]
    signals = {tuple(sorted(r["slice"].items())): r for r in all_rows(
        """SELECT s.slice, s.value FROM ops.lens_signals s JOIN ops.lens_runs r ON r.id=s.run_id
           WHERE r.lens_id='liquidity_runway' AND r.publication_id=:p
           AND s.check_id='runway'""", {"p": pub["id"]})}
    as_of = pub["as_of"]
    end = as_of + timedelta(days=91)

    def coverage(filters):
        free = float(oracle.value("FREE_CASH", filters=filters) or 0)
        payments = float(oracle.value("SCHEDULED_PAYMENTS", filters=filters,
                                      date_to=end) or 0)
        receipts = float(oracle.value("SCHEDULED_RECEIPTS", filters=filters,
                                      date_from=as_of + timedelta(days=1), date_to=end) or 0)
        need = payments - receipts
        return None if need <= 0 else free / need

    assert float(signals[()]["value"]) == pytest.approx(coverage(None), rel=1e-6)
    businesses = [k for k in signals if k]
    assert businesses
    for key in businesses:
        business = dict(key)["business"]
        expected = coverage({"business": business})
        value = signals[key]["value"]
        assert (value is None) == (expected is None)
        if expected is not None:
            assert float(value) == pytest.approx(expected, rel=1e-6)


# -- restatement

def test_restatements_are_quiet_on_the_sample_and_catch_a_changed_closed_month(
        client, loads, tuned):
    walk(client, loads)
    assert not all_rows("SELECT 1 FROM app.findings WHERE lens_id='restatements'")
    latest = loads[2]
    with engine("admin").begin() as conn:
        # An operating cost line, in September, in an entity whose September was closed on
        # the middle load.
        line = conn.execute(text("""
            SELECT g.entry_id FROM analytics.fact_gl_entry g
            JOIN analytics.dim_account a ON a.batch_id=g.batch_id
                 AND a.account_code=g.account_code
            JOIN analytics.fact_period_close c ON c.batch_id=:middle
                 AND c.entity_code=g.entity_code AND c.period_month='2026-09-01'
                 AND c.status='Closed'
            WHERE g.batch_id=:b AND a.account_class='Expense'
              AND a.statement_line <> 'Cost of sales'
              AND g.posting_date BETWEEN '2026-09-01' AND '2026-09-30'
            ORDER BY g.debit_aed DESC, g.entry_id LIMIT 1"""),
            {"b": latest["batch_id"], "middle": loads[1]["batch_id"]}).mappings().one()
        conn.execute(text("""UPDATE analytics.fact_gl_entry SET debit_aed=debit_aed+400000
                             WHERE batch_id=:b AND entry_id=:e"""),
                     {"b": latest["batch_id"], "e": line["entry_id"]})
    try:
        assert client.post(f"{P}/lenses/restatements/run").status_code == 202
        drain()
        rows = [dict(r) for r in all_rows(
            "SELECT * FROM app.findings WHERE lens_id='restatements' AND status='open'")]
        assert len(rows) == 1, [r["fingerprint"] for r in rows]
        found = rows[0]
        assert found["window_key"] == "2026-09" and found["severity"] == "high"
        assert float(found["impact_aed"]) == pytest.approx(400_000, abs=1)
        assert found["polarity"] == "trust" and "entity" in found["slice"]
        explanation = found["evidence"]["explanation"]
        assert explanation["kind"] == "decomposition"
        assert explanation["dimension"] == "account_name"
        assert explanation["rows"][0]["contribution"] == pytest.approx(400_000, abs=1)
    finally:
        with engine("admin").begin() as conn:
            conn.execute(text("""UPDATE analytics.fact_gl_entry SET debit_aed=debit_aed-400000
                                 WHERE batch_id=:b AND entry_id=:e"""),
                         {"b": latest["batch_id"], "e": line["entry_id"]})


# -- access

def restricted_persona():
    row = one("""SELECT id, businesses FROM app.personas
                 WHERE jsonb_typeof(businesses)='array' AND jsonb_typeof(projects)<>'array'
                 ORDER BY sort_order LIMIT 1""")
    assert row, "the sample has a persona limited to some businesses"
    return row["id"], set(row["businesses"])


def test_a_restricted_person_sees_only_findings_inside_their_businesses(client, loads, tuned):
    walk(client, loads[:2])
    persona, businesses = restricted_persona()
    everyone = client.get(f"{P}/findings?status=all").json()["findings"]
    theirs = client.get(f"{P}/findings?status=all", headers=as_persona(persona)).json()
    theirs = theirs["findings"]
    assert everyone and len(theirs) < len(everyone)
    assert all(f["slice"].get("business") in businesses for f in theirs)
    hidden = next(f for f in everyone if f["slice"].get("business") not in businesses)
    response = client.get(f"{P}/findings/{hidden['id']}", headers=as_persona(persona))
    assert response.status_code == 404
    assert client.post(f"{P}/lenses/collections_watch/run",
                       headers=as_persona(persona)).status_code == 403


def test_project_access_is_matched_by_code_and_name(client, loads, tuned):
    activate(client, loads[0])
    row = one("""SELECT id FROM app.personas WHERE jsonb_typeof(projects)='array'
                 ORDER BY sort_order LIMIT 1""")
    seen = client.get(f"{P}/findings?status=all", headers=as_persona(row["id"])).json()
    projects = {f["slice"].get("project") for f in seen["findings"]}
    assert projects == {"Treppan Tower"}, projects


# -- dismissal and acknowledgement

def test_dismiss_needs_a_reason_and_keeps_the_finding_quiet(client, loads, tuned):
    activate(client, loads[0])
    row = finding(TRT_OCTOBER)
    assert client.post(f"{P}/findings/{row['id']}/dismiss",
                       json={"reason": "because"}).status_code == 422
    body = client.post(f"{P}/findings/{row['id']}/dismiss",
                       json={"reason": "known_event", "note": "Handover delayed"}).json()
    assert body["status"] == "dismissed" and body["dismissed_reason"] == "known_event"
    assert client.post(f"{P}/findings/{row['id']}/acknowledge").status_code == 409
    activate(client, loads[1])  # smaller shortfall on the next load: stays dismissed
    assert finding(TRT_OCTOBER)["status"] == "dismissed"
    assert events(TRT_OCTOBER)[-1] == "seen"


# -- historical runs

def test_reactivating_an_old_load_moves_no_finding(client, loads, tuned):
    walk(client, loads)
    before = {r["fingerprint"]: (r["status"], r["seen_count"], str(r["last_publication_id"]))
              for r in all_rows("SELECT * FROM app.findings")}
    activate(client, loads[0])  # its runs exist already; force them again
    for lens in ("collections_watch", "liquidity_runway"):
        assert client.post(f"{P}/lenses/{lens}/run").status_code == 202
    drain()
    after = {r["fingerprint"]: (r["status"], r["seen_count"], str(r["last_publication_id"]))
             for r in all_rows("SELECT * FROM app.findings")}
    assert after == before
    runs = all_rows("""SELECT historical FROM ops.lens_runs WHERE publication_id=:p
                       AND lens_id IN ('collections_watch','liquidity_runway')""",
                    {"p": loads[0]["id"]})
    assert runs and all(r["historical"] for r in runs)


# -- the model

def test_lens_runs_succeed_without_a_model(client, loads, tuned):
    activate(client, loads[0], NoModel())
    rows = all_rows("SELECT headline, narrative FROM app.findings")
    assert rows and all(r["headline"] and r["narrative"] is None for r in rows)
    trt = finding(TRT_OCTOBER)
    assert trt["headline"].startswith("Treppan Tower collected 57") or \
        trt["headline"].startswith("Treppan Tower collected")
    assert "Oct 2026" in trt["headline"] and "AED" in trt["headline"]


class Inventive(FakeModels):
    """A model that types a figure of its own."""

    def structured(self, schema, system, payload):
        from app.contracts import Narrative

        if schema is Narrative and payload.get("task") == "lens_finding":
            return Narrative(headline="Collections", paragraphs=["Collections fell 12 percent."])
        return super().structured(schema, system, payload)


def test_a_narrative_with_figures_of_its_own_is_dropped(client, loads, tuned):
    activate(client, loads[0], Inventive())
    trt = finding(TRT_OCTOBER)
    assert trt["narrative"] is None and trt["headline"]


def test_surfaced_findings_get_a_grounded_narrative(client, loads, tuned):
    activate(client, loads[0])
    surfaced = all_rows("SELECT narrative FROM app.findings WHERE surfaced_publication_id=:p",
                        {"p": loads[0]["id"]})
    assert surfaced and all(r["narrative"] and r["narrative"]["paragraphs"] for r in surfaced)


# -- tasks

def test_a_finding_becomes_a_task_on_its_figure(client, loads, tuned):
    activate(client, loads[0])
    row = finding(TRT_OCTOBER)
    created = client.post(f"{P}/findings/{row['id']}/task", json={"owner_id": "cfo"})
    assert created.status_code == 201, created.json()
    task = one("SELECT * FROM app.tasks WHERE id=:t", {"t": created.json()["task_id"]})
    assert task["measure_id"] == "COLLECTIONS_VS_PLAN" and str(task["finding_id"]) == \
        str(row["id"])
    assert task["target_op"] == "gte" and float(task["target_value"]) == 90
    assert task["request"]["date_from"] == "2026-10-01"
    assert task["request"]["filters"]["project"] == "Treppan Tower"
    assert events(TRT_OCTOBER)[-1] == "task_created"
    runway = one("SELECT id FROM app.findings WHERE lens_id='liquidity_runway' LIMIT 1")
    if runway:
        assert client.post(f"{P}/findings/{runway['id']}/task",
                           json={"owner_id": "cfo"}).status_code == 422


# -- the brief

def test_the_brief_lists_the_surfaced_findings(client, loads, tuned):
    from app.workflows import run_brief

    activate(client, loads[0])
    brief = run_brief(loads[0], None, FakeModels(), lambda *a, **k: None)
    assert brief["findings"]
    assert {f["lens_id"] for f in brief["findings"]} <= {
        "collections_watch", "liquidity_runway", "cash_opportunities", "restatements"}
    assert any(d["title"] == "What the lenses found" for d in brief["datasets"])
    assert brief["provenance"]["lenses_pending"] == []


# -- validation

def test_an_invalid_lens_fails_validation_by_name(client, loads):
    from app.domain import model_for
    from app.lenses import lenses_of, validate_lenses

    model = model_for(loads[-1]["semantic_version"])
    validate_lenses(model)
    broken = copy.deepcopy(model.data)
    lens = next(lens for lens in broken["lenses"] if lens["id"] == "collections_watch")
    lens["checks"][0]["measure"] = "NOT_A_MEASURE"
    from app.domain import Model

    with pytest.raises(ValueError, match="Lens collections_watch is not valid"):
        validate_lenses(Model(broken))
    assert lenses_of(model)
    assert FULL_ACCESS and date


def test_runway_shrinking_only_fires_near_the_danger_zone(client, loads, tuned):
    walk(client, loads)
    fired = all_rows("""SELECT s.value FROM ops.lens_signals s JOIN ops.lens_runs r ON r.id=s.run_id
                        WHERE r.lens_id='liquidity_runway' AND s.check_id='runway_shrinking'
                        AND s.fired""")
    assert all(float(r["value"]) < 2.0 for r in fired)


def in_scope(slice_, persona_row, names):
    from app.lenses import visible

    return visible({"slice": slice_ or {}}, persona_row, names)


def test_evidence_never_carries_figures_from_outside_the_readers_access(client, loads, tuned):
    """Figures are computed with full access; what a restricted reader receives must stay
    inside their businesses and projects, the place a finding was located from included."""
    from app.lenses import project_names

    walk(client, loads[:2])
    names = project_names(loads[1])
    stored = finding(TRT_OCTOBER)
    assert stored["evidence"]["context"]["parent"]["label"] == "Development"  # held, not shown
    restricted = all_rows("""SELECT id, businesses, projects FROM app.personas
                             WHERE jsonb_typeof(businesses)='array'""")
    assert restricted
    for persona in restricted:
        me = dict(persona)
        listed = client.get(f"{P}/findings?status=all", headers=as_persona(me["id"])).json()
        for item in listed["findings"]:
            detail = client.get(f"{P}/findings/{item['id']}", headers=as_persona(me["id"]))
            evidence = detail.json()["evidence"]
            assert in_scope(item["slice"], me, names)
            context = evidence.get("context") or {}
            if context.get("parent"):
                assert in_scope(context["parent"]["slice"], me, names), (me["id"], item)
            for part in (context.get("spread") or {}).get("top", []):
                assert in_scope(part["slice"], me, names), (me["id"], item)
    trt = one("SELECT id FROM app.personas WHERE jsonb_typeof(projects)='array' LIMIT 1")["id"]
    seen = client.get(f"{P}/findings/{stored['id']}", headers=as_persona(trt)).json()
    assert "parent" not in seen["evidence"]["context"]
    assert client.get(f"{P}/findings/{stored['id']}").json()["evidence"]["context"]["parent"]


class Recording(FakeModels):
    """Records what each lens narration is given."""

    def __init__(self):
        super().__init__()
        self.lens_payloads = []

    def structured(self, schema, system, payload):
        if payload.get("task") == "lens_finding":
            self.lens_payloads.append(payload)
        return super().structured(schema, system, payload)


def test_the_model_is_never_given_figures_from_where_a_finding_was_located(client, loads,
                                                                           tuned):
    import json

    from app.lenses import slice_label

    model = Recording()
    activate(client, loads[0], model)
    located = [dict(r) for r in all_rows(
        """SELECT f.slice, f.window_label, f.impact_aed, f.value, f.check_id,
                  f.evidence->'context' AS context FROM app.findings f
           WHERE f.surfaced_publication_id=:p AND f.narrative IS NOT NULL
           AND f.evidence->'context' ? 'parent'""", {"p": loads[0]["id"]})]
    assert located and model.lens_payloads
    assert all("located" not in p["context"] for p in model.lens_payloads)
    for row in located:
        mine = [p for p in model.lens_payloads
                if p["context"]["where"] == slice_label(row["slice"])
                and p["context"]["period"] == row["window_label"]]
        assert len(mine) == 1, row
        sent = json.dumps(mine[0], default=str)
        assert mine[0]["context"]["located_under"] == row["context"]["parent"]["label"]
        own = {float(row["impact_aed"]), float(row["value"] or 0)}
        parent = row["context"]["parent"]
        for figure in (parent["impact"], parent["value"]):
            if figure is None or float(figure) in own:
                continue  # the whole of the parent sits in this finding: its own figure
            assert str(figure) not in sent, (row["slice"], figure)


def test_slices_come_back_top_level_first(client, loads, tuned):
    activate(client, loads[0])
    stored = finding(TRT_OCTOBER)
    assert list(stored["slice"]) == ["project", "business"]  # jsonb's own key order
    shown = client.get(f"{P}/findings/{stored['id']}").json()
    assert list(shown["slice"]) == ["business", "project"]
    listed = client.get(f"{P}/findings?project=Treppan%20Tower&status=all").json()["findings"]
    assert all(list(f["slice"])[0] == "business" for f in listed)
