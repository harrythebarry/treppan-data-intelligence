"""Data admin: recently deleted, the audit, KPI sign-off, loads, source changes, the schedule and
mapping suggestions."""

import json
from datetime import timedelta
from uuid import uuid4

import pytest
from sqlalchemy import text

from app.db import engine
from app.platform import lifecycle
from tests.conftest import as_persona

D = "/api/data/v1"
ADMIN = as_persona("data_admin")      # holds admin and sources
CERTIFIER = as_persona("cfo")         # holds certify
NOBODY = as_persona("hospitality_head")


def key(headers=None, **extra):
    return {**(headers or {}), "Idempotency-Key": uuid4().hex, **extra}


# ---------------------------------------------------------------- recently deleted

@pytest.fixture
def things():
    """A type some module registered with the kernel: the admin list knows it by the registry only."""
    with engine("admin").begin() as conn:
        conn.execute(text(f"""CREATE TABLE IF NOT EXISTS di.admin_probe (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(), title text NOT NULL,
            kept boolean NOT NULL DEFAULT false, {lifecycle.LIFECYCLE_COLUMNS})"""))
    lifecycle.register("probe", "di.admin_probe", is_record="kept", name_column="title")
    yield
    lifecycle.REGISTRY.pop("probe", None)


def thing(title, by, days_ago=1, kept=False):
    with engine("admin").begin() as conn:
        return str(conn.execute(text(
            """INSERT INTO di.admin_probe(title,kept,created_by,deleted_at,deleted_by)
               VALUES(:t,:k,:by, now()-make_interval(days=>:d), :by) RETURNING id"""),
            {"t": title, "k": kept, "by": by, "d": days_ago}).scalar_one())


def test_recently_deleted_lists_every_registered_type_and_each_person_sees_their_own(
        client, things):
    mine, theirs = thing("Cash board", "cfo"), thing("Sales board", "hod")
    thing("A closed room", "cfo", kept=True)       # a record is never listed
    thing("Too old", "cfo", days_ago=45)
    everyone = client.get(D + "/deleted", headers=ADMIN).json()["items"]
    assert {d["id"] for d in everyone} == {mine, theirs}
    one = next(d for d in everyone if d["id"] == mine)
    assert one["type"] == "probe" and one["name"] == "Cash board" and one["deletedBy"] == "cfo"
    assert one["restoreUntil"] and one["deletedAt"]
    own = client.get(D + "/deleted", headers=CERTIFIER).json()["items"]
    assert [d["id"] for d in own] == [mine]
    assert client.get(D + "/deleted", headers=NOBODY).json()["items"] == []


def test_restore_is_for_the_deleter_or_the_administrator_within_30_days(client, things):
    mine, theirs, old = thing("Mine", "cfo"), thing("Theirs", "hod"), thing("Old", "cfo", 45)
    path = lambda i: f"{D}/deleted/probe/{i}:restore"  # noqa: E731
    assert client.post(path(theirs), headers=key(CERTIFIER)).status_code == 403
    assert client.post(path(old), headers=key(CERTIFIER)).status_code == 404
    assert client.post(path("00000000-0000-0000-0000-000000000000"), headers=key(ADMIN)).status_code == 404
    assert client.post(f"{D}/deleted/nothing/{mine}:restore", headers=key(ADMIN)).status_code == 404
    assert client.post(path(mine), headers=key(CERTIFIER)).status_code == 200
    assert client.post(path(theirs), headers=key(ADMIN)).status_code == 200
    with engine("admin").connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM di.admin_probe WHERE deleted_at IS NULL")
                            ).scalar() == 2
        actions = [r[0] for r in conn.execute(text(
            "SELECT action FROM di.audit WHERE action='probe.restored'"))]
    assert len(actions) == 2


def test_the_purge_removes_old_deletions_and_never_a_record(client, things):
    old, record = thing("Old", "cfo", 45), thing("Record", "cfo", 45, kept=True)
    fresh = thing("Fresh", "cfo", 2)
    with engine().begin() as conn:
        lifecycle.purge(conn)
    with engine("admin").connect() as conn:
        left = {str(r[0]) for r in conn.execute(text("SELECT id FROM di.admin_probe"))}
    assert left == {record, fresh} and old not in left


# ---------------------------------------------------------------- the audit

def change_a_grant(client):
    role = client.get(D + "/access/roles", headers=ADMIN).json()["items"][0]["id"]
    r = client.patch(f"{D}/access/roles/{role}/grants", headers=key(ADMIN),
                     json={"parts": {"lens": False}, "reason": "Audit searchable reason zebra"})
    assert r.status_code == 200, r.text
    return role


def test_the_audit_is_searchable_filterable_pageable_and_for_the_administrator(client):
    role = change_a_grant(client)
    found = client.get(D + "/audit", params={"q": "zebra"}, headers=ADMIN).json()["items"]
    assert [e["action"] for e in found] == ["access.changed"]
    assert found[0]["object"] == {"type": "role", "id": role} and found[0]["actor"] == "data_admin"
    assert found[0]["reason"].endswith("zebra") and found[0]["scope"]
    by_type = client.get(D + "/audit", params={"type": "role", "actor": "data_admin"}, headers=ADMIN)
    assert by_type.json()["items"][0]["id"] == found[0]["id"]
    assert client.get(D + "/audit", params={"q": "no-such-words"}, headers=ADMIN).json()["items"] == []
    # words are not patterns
    assert client.get(D + "/audit", params={"q": "%"}, headers=ADMIN).json()["items"] == []
    change_a_grant(client)
    first = client.get(D + "/audit", params={"limit": 1}, headers=ADMIN).json()
    assert len(first["items"]) == 1 and first["next"]
    second = client.get(D + "/audit", params={"limit": 1, "cursor": first["next"]}, headers=ADMIN).json()
    assert second["items"][0]["id"] != first["items"][0]["id"]
    export = client.get(D + "/audit", params={"limit": 100000}, headers=ADMIN)
    assert export.status_code == 200 and len(export.json()["items"]) >= 2
    assert client.get(D + "/audit", headers=CERTIFIER).status_code == 403
    assert client.get(D + "/audit", headers=NOBODY).status_code == 403


def test_the_audit_cannot_be_changed(client):
    change_a_grant(client)
    with pytest.raises(Exception):  # noqa: B017 - the database refuses
        with engine().begin() as conn:
            conn.execute(text("DELETE FROM di.audit"))


# ---------------------------------------------------------------- KPIs

def catalogue(client, headers=CERTIFIER):
    return client.get(D + "/admin/kpis", params={"limit": 200}, headers=headers).json()["items"]


def add_watch(measure):
    from app.db import publication
    from app.semantic_model import clear_review_cache

    with engine("admin").begin() as conn:
        conn.execute(text(
            """INSERT INTO ops.watch_items(batch_id,kind,subject,detail,measures,status)
               VALUES(:b,'test','probe','Probe change',CAST(:m AS jsonb),'open')"""),
            {"b": publication()["batch_id"], "m": json.dumps([measure])})
    clear_review_cache()


def test_the_catalogue_shows_owner_domain_and_sign_off_state(client):
    items = catalogue(client)
    assert items and all(i["owner"] and i["domain"] and i["signoffState"] for i in items)
    assert catalogue(client, ADMIN)  # the administrator reads it too
    assert client.get(D + "/admin/kpis", headers=NOBODY).status_code == 403


def test_signing_off_needs_the_part_and_a_reason_and_is_audited(client):
    kpi = next(i for i in catalogue(client) if i["canCertify"])
    url = f"{D}/admin/kpis/{kpi['id']}:certify"
    assert not any(i["canCertify"] for i in catalogue(client, ADMIN))        # who only reads the list is offered nothing
    assert client.post(url, headers=key(ADMIN), json={"reason": "ok"}).status_code == 403
    assert client.post(url, headers=key(CERTIFIER), json={}).status_code == 422
    key_ = key(CERTIFIER)
    done = client.post(url, headers=key_, json={"reason": "Reconciled to the ledger"})
    assert done.status_code == 200 and done.json()["signoffState"] == "certified"
    assert done.json()["signedOffBy"] == "cfo"
    replay = client.post(url, headers=key_, json={"reason": "Reconciled to the ledger"})
    assert replay.headers.get("Idempotent-Replayed") == "true"
    again = client.post(url, headers=key(CERTIFIER), json={"reason": "twice"})
    assert again.status_code == 409
    events = client.get(D + "/audit", params={"type": "kpi"}, headers=ADMIN).json()["items"]
    assert events[0]["action"] == "kpi.certified" and events[0]["reason"] == "Reconciled to the ledger"


def test_a_sign_off_shows_wherever_the_kpi_does_and_lapses_when_its_definition_changes(client, monkeypatch):
    from app import semantic_model
    from app.db import publication

    def seen():
        tiles = [t for s in client.get("/api/v1/dashboards/standard/overview").json()["sections"]
                 for t in s["tiles"] if t["id"] == "FREE_CASH" or t.get("measure") == "FREE_CASH"]
        return client.get(D + "/kpis/FREE_CASH").json()["cert"], tiles[0]["signoff"]["state"]

    assert "certified" not in seen()
    done = client.post(f"{D}/admin/kpis/FREE_CASH:certify", headers=key(CERTIFIER), json={"reason": "Agreed"})
    assert done.status_code == 200, done.text
    assert seen() == ("certified", "certified")

    # The same sign-off, seen from a load whose definition of the KPI is another one.
    real, now = semantic_model._meanings, publication()["semantic_version"]
    with engine("admin").begin() as conn:
        conn.execute(text("""INSERT INTO semantic.models SELECT (jsonb_populate_record(m, jsonb_build_object(
            'semantic_version', 'earlier'))).* FROM semantic.models m WHERE semantic_version=:v"""), {"v": now})
        earlier = conn.execute(text("""INSERT INTO ops.publications SELECT (jsonb_populate_record(p,
            jsonb_build_object('id', gen_random_uuid(), 'semantic_version', 'earlier'))).*
            FROM ops.publications p WHERE semantic_version=:v LIMIT 1 RETURNING id"""), {"v": now}).scalar()
        conn.execute(text("UPDATE di.admin_kpi_signoffs SET load_id=:l WHERE kpi='FREE_CASH'"), {"l": str(earlier)})
    try:
        assert seen()[0] == "certified"         # another version, the same meaning
        monkeypatch.setattr(semantic_model, "_meanings", lambda v: real(v) if v == now else {
            **real(v), "FREE_CASH": {"definition": "Something else"}})
        assert "certified" not in seen()
        row = next(i for i in catalogue(client) if i["id"] == "FREE_CASH")
        assert row["canCertify"] and "changed since" in row["signoff"]
        again = client.post(f"{D}/admin/kpis/FREE_CASH:certify", headers=key(CERTIFIER), json={"reason": "Again"})
        assert again.status_code == 200 and seen()[0] == "certified"
    finally:
        with engine("admin").begin() as conn:
            conn.execute(text("DELETE FROM ops.publications WHERE id=:i"), {"i": earlier})
            conn.execute(text("DELETE FROM semantic.models WHERE semantic_version='earlier'"))


def test_a_kpi_that_does_not_reconcile_is_under_review_and_never_certified(client):
    kpi = next(i for i in catalogue(client) if i["canCertify"])
    add_watch(kpi["id"])
    flagged = next(i for i in catalogue(client) if i["id"] == kpi["id"])
    assert flagged["signoffState"] == "under_review" and flagged["reasons"]
    refused = client.post(f"{D}/admin/kpis/{kpi['id']}:certify", headers=key(CERTIFIER),
                          json={"reason": "please"})
    assert refused.status_code == 422 and "reconcile" in refused.json()["detail"]
    # a sign-off given earlier does not keep it certified once it stops reconciling
    other = next(i for i in catalogue(client) if i["canCertify"])
    client.post(f"{D}/admin/kpis/{other['id']}:certify", headers=key(CERTIFIER), json={"reason": "ok"})
    add_watch(other["id"])
    assert next(i for i in catalogue(client) if i["id"] == other["id"])["signoffState"] == "under_review"


def test_a_source_change_is_explained_with_a_reason_and_leaves_review(client):
    kpi = next(i for i in catalogue(client) if i["canCertify"])
    add_watch(kpi["id"])
    items = client.get(D + "/admin/source-changes", headers=CERTIFIER).json()["items"]
    item = next(i for i in items if i["subject"] == "probe")
    url = f"{D}/admin/source-changes/{item['id']}:explain"
    assert client.post(url, headers=key(CERTIFIER), json={}).status_code == 422
    assert client.post(url, headers=key(NOBODY), json={"reason": "x"}).status_code == 403
    assert client.post(url, headers=key(CERTIFIER), json={"reason": "Booked twice, fixed"}).status_code == 200
    now = next(i for i in catalogue(client) if i["id"] == kpi["id"])
    assert now["signoffState"] != "under_review", now
    assert client.get(D + "/audit", params={"type": "source_change"}, headers=ADMIN).json()["items"]


# ---------------------------------------------------------------- loads and the schedule

def test_loads_list_with_dates_and_controls_and_activation_needs_sources_and_a_reason(client):
    loads = client.get(D + "/admin/loads", headers=ADMIN).json()["items"]
    assert len(loads) == 3 and sum(load["active"] for load in loads) == 1
    older = next(load for load in loads if not load["active"])
    assert older["asOf"] and older["label"] and "controlsTotal" in older
    controls = client.get(f"{D}/admin/loads/{older['id']}/controls", headers=ADMIN).json()["items"]
    assert controls and all(set(c) == {"id", "label", "source", "status"} for c in controls)
    url = f"{D}/admin/loads/{older['id']}:activate"
    assert client.post(url, headers=key(CERTIFIER), json={"reason": "x"}).status_code == 403
    assert client.post(url, headers=key(ADMIN), json={}).status_code == 422
    assert client.post(f"{D}/admin/loads/nope:activate", headers=key(ADMIN),
                       json={"reason": "x"}).status_code == 404
    done = client.post(url, headers=key(ADMIN), json={"reason": "Re-reading the October load"})
    assert done.status_code == 200, done.text
    now = client.get(D + "/admin/loads", headers=ADMIN).json()["items"]
    assert [load["id"] for load in now if load["active"]] == [older["id"]]
    event = client.get(D + "/audit", params={"type": "load"}, headers=ADMIN).json()["items"][0]
    assert event["action"] == "load.activated" and event["reason"] == "Re-reading the October load"


def test_the_refresh_schedule_is_changed_with_a_reason_and_audited(client, database):
    from cryptography.fernet import Fernet
    from pydantic import SecretStr

    from app.config import settings
    from tests.test_integrations import create as make

    settings().integration_secret_key = SecretStr(Fernet.generate_key().decode())
    made = make(client, name="Schedule me", connector="extract_folder",
                settings={"path": str(database["input_dir"])})
    listed = client.get(D + "/admin/schedule", headers=ADMIN).json()["items"]
    assert [s["id"] for s in listed] == [made["id"]] and listed[0]["schedule"] == "manual"
    url = f"{D}/admin/schedule/{made['id']}"
    body = {"schedule": "daily", "scheduleTime": "05:30", "enabled": True}
    assert client.put(url, headers=key(ADMIN), json=body).status_code == 422
    assert client.put(url, headers=key(CERTIFIER), json={**body, "reason": "x"}).status_code == 403
    assert client.put(url, headers=key(ADMIN), json={**body, "schedule": "yearly", "reason": "x"}
                      ).status_code == 422
    done = client.put(url, headers=key(ADMIN), json={**body, "reason": "Before the finance stand-up"})
    assert done.status_code == 200 and done.json()["nextRunAt"]
    assert client.get(D + "/admin/schedule", headers=ADMIN).json()["items"][0]["schedule"] == "daily"
    assert client.get(D + "/audit", params={"type": "connection"}, headers=ADMIN).json()["items"][0][
        "action"] == "schedule.changed"


# ---------------------------------------------------------------- mappings

def test_a_name_match_is_only_a_suggestion_until_a_person_accepts_it(client):
    from app.brain import use_brain
    from app.brain.schemas import Company, Org, Project
    from app.brain.stub import StubBrain

    org = Org(companies=(Company("co-new", "Hospitality"), Company("co-odd", "Mystery Co")),
              departments=(), projects=(Project(id="prj-new", name="Unknown Project",
                                               company_id="co-new"),))
    with use_brain(StubBrain(org=org)):
        got = client.get(D + "/admin/mappings/suggestions", headers=ADMIN).json()["items"]
    by_id = {i["brainId"]: i for i in got}
    assert by_id["co-new"]["suggestion"] == {"business": "Hospitality"}
    assert by_id["co-odd"]["suggestion"] is None and by_id["prj-new"]["suggestion"] is None
    # nothing was mapped by asking, so the place is still seen only at the group
    mapped = client.get(D + "/access/mappings", params={"limit": 200}, headers=ADMIN).json()["items"]
    assert not {"co-new", "co-odd", "prj-new"} & {m["brainId"] for m in mapped}
    assert client.get(D + "/admin/mappings/suggestions", headers=NOBODY).status_code == 403
    accepted = client.put(f"{D}/access/mappings/company/co-new", headers=key(ADMIN),
                          json={"items": [{"business": "Hospitality"}], "reason": "Same company"})
    assert accepted.status_code == 200
    with use_brain(StubBrain(org=org)):
        left = client.get(D + "/admin/mappings/suggestions", headers=ADMIN).json()["items"]
    assert "co-new" not in {i["brainId"] for i in left}


def test_helpers_fold_names():
    from app.modules.admin.service import fold

    assert fold("Tréppan  Tower!") == "treppan tower"
    assert timedelta(days=lifecycle.RESTORE_DAYS).days == 30
