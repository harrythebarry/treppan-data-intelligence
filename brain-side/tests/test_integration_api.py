from __future__ import annotations

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from devbrain.seed import load_seed
from devbrain.services import DevBrainServices
from devbrain.store import Store
from integration_api import BrainServices, build_integration_router

TOKEN = "test-service-token"
ENGINE = {"Authorization": f"Bearer {TOKEN}"}


def make(token: str = TOKEN) -> tuple[AsyncClient, DevBrainServices]:
    services = DevBrainServices(load_seed(), Store(":memory:"))
    app = FastAPI()
    app.include_router(build_integration_router(services=services, service_token=token))
    return AsyncClient(transport=ASGITransport(app), base_url="http://test"), services


def as_(person: str, **extra: str) -> dict[str, str]:
    return {**ENGINE, "X-Acting-Person": person, **extra}


TASK = {"link_id": "lnk-1", "project_id": "prj-trt", "owner_id": "layla", "due_date": "2027-01-15",
        "title": "Raise collections on Tréppan Tower to its target", "watchers": ["hana"]}


def test_devbrains_services_satisfy_the_protocol_brain_implements():
    assert isinstance(DevBrainServices(load_seed(), Store(":memory:")), BrainServices)


@pytest.mark.asyncio
async def test_every_route_refuses_a_missing_or_wrong_service_credential():
    client, _ = make()
    async with client:
        for method, path in (("GET", "/internal/data/v1/meta"), ("GET", "/internal/data/v1/org"),
                             ("POST", "/internal/data/v1/tasks"), ("POST", "/internal/data/v1/notifications")):
            for headers in ({}, {"Authorization": "Bearer wrong"}, {"Authorization": TOKEN + "x"}):
                r = await client.request(method, path, headers=headers, json={})
                assert r.status_code == 401, (method, path, headers)
                assert r.json()["detail"]["code"] == "unauthenticated"


@pytest.mark.asyncio
async def test_with_no_credential_configured_every_call_is_refused():
    client, _ = make(token="")
    async with client:
        r = await client.get("/internal/data/v1/meta", headers={"Authorization": "Bearer "})
    assert r.status_code == 401


@pytest.mark.asyncio
async def test_people_org_and_positions():
    client, _ = make()
    async with client:
        meta = (await client.get("/internal/data/v1/meta", headers=ENGINE)).json()
        people = (await client.get("/internal/data/v1/people?ids=rania,layla&ids=nobody", headers=ENGINE)).json()
        found = (await client.get("/internal/data/v1/people/search?q=lay", headers=ENGINE)).json()
        org = (await client.get("/internal/data/v1/org", headers=ENGINE)).json()
        pos = (await client.get("/internal/data/v1/people/karim/positions", headers=ENGINE)).json()
        missing = await client.get("/internal/data/v1/people/nobody/positions", headers=ENGINE)
    assert meta == {"contract": "1", "service": "devbrain"}
    assert [p["id"] for p in people["items"]] == ["rania", "layla"]
    assert set(people["items"][0]) == {"id", "name", "title", "initials", "active"}  # no contact detail
    assert found["items"][0]["id"] == "layla"
    assert {c["name"] for c in org["companies"]} >= {"Fakhruddin Hospitality", "Fakhruddin Trading"}
    finops = next(p for p in org["projects"] if p["id"] == "prj-finops-development")
    assert [a["name"] for a in finops["work_areas"]] == ["Receivables", "Treasury", "Tax", "Payables", "Close"]
    assert pos == {"person_id": "karim", "active": True,
                   "positions": [{"role": "hod", "at": "department", "ref": "dep-dev-delivery"}],
                   "perms": ["data.finance:read", "databoards:publish", "datarooms:open", "evidence:playbooks"]}
    assert missing.status_code == 404 and missing.json()["detail"]["code"] == "not_found"


@pytest.mark.asyncio
async def test_as_the_person_routes_need_a_known_active_person():
    client, _ = make()
    async with client:
        none = await client.post("/internal/data/v1/tasks", json=TASK, headers={**ENGINE, "Idempotency-Key": "k"})
        inactive = await client.post("/internal/data/v1/tasks", json=TASK, headers=as_("sami", **{"Idempotency-Key": "k"}))
        unknown = await client.get("/internal/data/v1/meetings/series", headers=as_("ghost"))
    assert none.status_code == 422
    assert inactive.status_code == 403 and unknown.status_code == 403


@pytest.mark.asyncio
async def test_raising_a_task_is_idempotent_and_refuses_a_figure_or_a_missing_key():
    client, _ = make()
    async with client:
        first = await client.post("/internal/data/v1/tasks", json=TASK, headers=as_("hana", **{"Idempotency-Key": "k1"}))
        again = await client.post("/internal/data/v1/tasks", json=TASK, headers=as_("hana", **{"Idempotency-Key": "k1"}))
        other = await client.post("/internal/data/v1/tasks", json={**TASK, "title": "Something else"},
                                  headers=as_("hana", **{"Idempotency-Key": "k1"}))
        figure = await client.post("/internal/data/v1/tasks", json={**TASK, "title": "Raise collections to 90%"},
                                   headers=as_("hana", **{"Idempotency-Key": "k2"}))
        figure_text = await client.post("/internal/data/v1/tasks", json={**TASK, "description": "AED 1.2M short"},
                                        headers=as_("hana", **{"Idempotency-Key": "k3"}))
        no_key = await client.post("/internal/data/v1/tasks", json=TASK, headers=as_("hana"))
    assert first.status_code == 201 and again.status_code == 200
    assert again.json()["id"] == first.json()["id"]
    task = first.json()
    assert task["raiser_id"] == "hana" and task["owner_id"] == "layla" and task["status"] == "open"
    assert task["link_id"] == "lnk-1" and task["url"].startswith("/projects/prj-trt/tasks/")
    assert other.status_code == 409 and other.json()["detail"]["code"] == "idempotency_mismatch"
    assert figure.status_code == 422 and figure.json()["detail"]["code"] == "figure_in_title"
    assert figure_text.status_code == 422 and figure_text.json()["detail"]["code"] == "figure_in_title"
    assert no_key.status_code == 422


@pytest.mark.asyncio
async def test_a_task_is_raised_with_the_persons_own_rights():
    client, _ = make()
    async with client:
        # yousef is on Tréppan Tower only; Lake Central is not his to raise work on.
        r = await client.post("/internal/data/v1/tasks", json={**TASK, "project_id": "prj-lkc"},
                              headers=as_("yousef", **{"Idempotency-Key": "k"}))
        missing = await client.post("/internal/data/v1/tasks", json={**TASK, "project_id": "prj-none"},
                                    headers=as_("rania", **{"Idempotency-Key": "k2"}))
    assert r.status_code == 403 and r.json()["detail"]["code"] == "forbidden"
    assert missing.status_code == 404


@pytest.mark.asyncio
async def test_confirming_an_owner_off_the_project_adds_them_and_a_work_area_files_it():
    client, _ = make()
    body = {**TASK, "project_id": "prj-finops-development", "work_area_id": "prj-finops-development-receivables",
            "owner_id": "hana"}
    async with client:
        before = (await client.get("/internal/data/v1/projects/prj-finops-development/members", headers=as_("rania"))).json()
        r = await client.post("/internal/data/v1/tasks", json=body, headers=as_("rania", **{"Idempotency-Key": "k"}))
        after = (await client.get("/internal/data/v1/projects/prj-finops-development/members", headers=as_("rania"))).json()
        wrong_area = await client.post("/internal/data/v1/tasks", json={**body, "work_area_id": "elsewhere"},
                                       headers=as_("rania", **{"Idempotency-Key": "k2"}))
    assert "hana" not in [m["person_id"] for m in before["items"]]
    assert r.status_code == 201 and r.json()["work_area_id"] == "prj-finops-development-receivables"
    hana = next(m for m in after["items"] if m["person_id"] == "hana")
    assert hana["open_tasks"] == 1
    assert wrong_area.status_code == 422


@pytest.mark.asyncio
async def test_facts_drive_the_state_brain_shows_and_a_repeat_changes_nothing():
    client, services = make()
    async with client:
        task = (await client.post("/internal/data/v1/tasks", json=TASK,
                                  headers=as_("hana", **{"Idempotency-Key": "k"}))).json()
        url = f"/internal/data/v1/tasks/{task['id']}/facts"
        fact = {"fact_id": "f1", "kind": "target_met", "load_id": "load-2", "at": "2026-12-16T06:10:00Z"}
        moved = (await client.post(url, json=fact, headers=ENGINE)).json()
        repeat = (await client.post(url, json=fact, headers=ENGINE)).json()
        services.set_status("layla", task["id"], "done")
        fact3 = {**fact, "fact_id": "f2", "load_id": "load-3", "kind": "target_met"}
        verified = (await client.post(url, json=fact3, headers=ENGINE)).json()
        review = (await client.post(url, json={**fact, "fact_id": "f3", "kind": "under_review"}, headers=ENGINE)).json()
        page = (await client.get(f"/internal/data/v1/tasks?link_ids=lnk-1&ids={task['id']}", headers=ENGINE)).json()
        nowhere = await client.post("/internal/data/v1/tasks/none/facts", json=fact, headers=ENGINE)
        no_filter = await client.get("/internal/data/v1/tasks", headers=ENGINE)
    assert moved["data_state"] == "figure_moved" and moved["applied"] is True
    assert repeat["applied"] is False and repeat["data_state"] == "figure_moved"
    assert verified["data_state"] == "verified"
    assert review["data_state"] == "under_review"
    assert [t["id"] for t in page["items"]] == [task["id"]] and page["next"] is None
    assert page["items"][0]["status"] == "done"
    assert nowhere.status_code == 404 and no_filter.status_code == 422


@pytest.mark.asyncio
async def test_task_pages_follow_the_cursor():
    client, _ = make()
    async with client:
        ids = []
        for n in range(3):
            r = await client.post("/internal/data/v1/tasks", json={**TASK, "link_id": f"lnk-{chr(97 + n)}"},
                                  headers=as_("rania", **{"Idempotency-Key": f"k{n}"}))
            ids.append(r.json()["id"])
        first = (await client.get("/internal/data/v1/tasks", params={"ids": ",".join(ids), "limit": 2},
                                  headers=ENGINE)).json()
        second = (await client.get("/internal/data/v1/tasks", params={"ids": ",".join(ids), "limit": 2,
                                                                       "cursor": first["next"]}, headers=ENGINE)).json()
    assert [t["id"] for t in first["items"] + second["items"]] == ids and second["next"] is None


@pytest.mark.asyncio
async def test_watching_is_done_as_the_person_and_twice_is_harmless():
    client, _ = make()
    async with client:
        task = (await client.post("/internal/data/v1/tasks", json=TASK,
                                  headers=as_("hana", **{"Idempotency-Key": "k"}))).json()
        url = f"/internal/data/v1/tasks/{task['id']}/watchers"
        once = (await client.post(url, json={"person_id": "karim"}, headers=as_("karim"))).json()
        twice = (await client.post(url, json={"person_id": "karim"}, headers=as_("karim"))).json()
        outsider = await client.post(url, json={"person_id": "daniel"}, headers=as_("daniel"))
    assert once["watchers"] == ["hana", "karim"] == twice["watchers"]
    assert outsider.status_code == 403


EVENT = {"id": "evt_1", "type": "signal.escalated", "at": "2026-12-15T06:10:00Z", "to": ["rania"],
         "object": {"type": "signal", "id": "sig-1"}, "text": "Tréppan Tower collections below plan, third load",
         "link": "/data/lens/sig-1", "channels": ["app"], "bundle": True}


@pytest.mark.asyncio
async def test_a_notification_is_delivered_once_and_never_carries_a_figure():
    client, services = make()
    async with client:
        first = await client.post("/internal/data/v1/notifications", json=EVENT, headers=ENGINE)
        again = await client.post("/internal/data/v1/notifications", json=EVENT, headers=ENGINE)
        figure = await client.post("/internal/data/v1/notifications",
                                   json={**EVENT, "id": "evt_2", "text": "Collections at 78%"}, headers=ENGINE)
        outside = await client.post("/internal/data/v1/notifications",
                                    json={**EVENT, "id": "evt_3", "link": "https://elsewhere.example/x"}, headers=ENGINE)
    assert first.status_code == 202 and first.json() == {"id": "evt_1", "accepted": True, "duplicate": False}
    assert again.json()["duplicate"] is True
    assert figure.status_code == 422 and figure.json()["detail"]["code"] == "figure_in_title"
    assert outside.status_code == 422
    assert [n["id"] for n in services.store.notifications_for("rania")] == ["evt_1"]


@pytest.mark.asyncio
async def test_context_search_shows_what_the_person_may_open_and_counts_the_rest():
    client, _ = make()
    body = {"terms": ["collections"], "kinds": ["meeting", "mail", "task"]}
    async with client:
        cfo = (await client.post("/internal/data/v1/context/search", json=body, headers=as_("rania"))).json()
        lead = (await client.post("/internal/data/v1/context/search", json=body, headers=as_("layla"))).json()
        period = (await client.post("/internal/data/v1/context/search",
                                    json={**body, "period": {"from": "2026-12-06", "to": "2026-12-31"}},
                                    headers=as_("rania"))).json()
    assert {i["id"] for i in cfo["items"]} == {"mtg-trt-1", "mail-trt-1", "task-mmg-1"} and cfo["hidden_count"] == 0
    assert {i["id"] for i in lead["items"]} == {"mtg-trt-1", "mail-trt-1"} and lead["hidden_count"] == 1
    assert [i["id"] for i in period["items"]] == ["mtg-trt-1"]


@pytest.mark.asyncio
async def test_meetings_are_read_as_the_person():
    client, _ = make()
    async with client:
        series = (await client.get("/internal/data/v1/meetings/series?project_id=prj-trt", headers=as_("layla"))).json()
        said = (await client.get("/internal/data/v1/meetings/mtg-trt-1/statements", headers=as_("layla"))).json()
        refused = await client.get("/internal/data/v1/meetings/mtg-close-1/statements", headers=as_("layla"))
        missing = await client.get("/internal/data/v1/meetings/none/statements", headers=as_("rania"))
    assert [s["id"] for s in series["items"]] == ["ser-trt-weekly"]
    assert said["meeting"]["series_id"] == "ser-trt-weekly" and len(said["items"]) == 3
    assert refused.status_code == 403 and missing.status_code == 404
