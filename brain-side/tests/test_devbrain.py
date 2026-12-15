from __future__ import annotations

import stat

import httpx
import jwt
import pytest
from httpx import ASGITransport, AsyncClient

from devbrain.main import create_app
from devbrain.settings import DevBrainConfig

ROUTES = {"contract": "1", "routes": [{"methods": ["GET"], "path": "/api/data/v1/boards"},
                                      {"methods": ["GET"], "path": "/api/v1/finance/overview"}]}


class Engine(httpx.AsyncBaseTransport):
    """The data engine, as devbrain reaches it."""

    def __init__(self) -> None:
        self.requests: list[httpx.Request] = []
        self.outbox: list[dict] = []
        self.acked: list[str] = []

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        await request.aread()
        self.requests.append(request)
        path = request.url.path
        if path == "/internal/v1/routes":
            return httpx.Response(200, json=ROUTES)
        if path == "/internal/v1/outbox:claim":
            return httpx.Response(200, json={"items": self.outbox})
        if path == "/internal/v1/outbox:ack":
            import json
            self.acked += json.loads(request.content)["ids"]
            return httpx.Response(200, json={"acknowledged": len(self.acked)})
        return httpx.Response(200, json={"items": [], "next": None})


def config(tmp_path, engine: Engine, **kw) -> DevBrainConfig:
    return DevBrainConfig(engine_url="http://engine", key_dir=tmp_path / "keys", db_path=":memory:",
                          service_token="svc-token", poll_outbox=False, engine_transport=engine, **kw)


def client_for(app) -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app), base_url="http://test")


async def sign_in(client: AsyncClient, person: str) -> dict:
    r = await client.post("/brain/dev/sign-in", json={"person": person})
    assert r.status_code == 200, r.text
    return r.json()


def test_keys_are_made_on_first_start_kept_private_and_reused(tmp_path):
    first = create_app(config(tmp_path, Engine()))
    private, public = tmp_path / "keys" / "private.pem", tmp_path / "keys" / "public.pem"
    assert private.exists() and public.exists()
    assert stat.S_IMODE(private.stat().st_mode) == 0o600
    assert b"PRIVATE" not in public.read_bytes()
    second = create_app(config(tmp_path, Engine()))
    assert first.state.signer.kid == second.state.signer.kid


def test_devbrain_refuses_production(monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    with pytest.raises(RuntimeError):
        DevBrainConfig.from_env()


def test_settings_come_from_the_names_the_image_uses(monkeypatch, tmp_path):
    monkeypatch.delenv("APP_ENV", raising=False)
    monkeypatch.setenv("DEVBRAIN_ENGINE_URL", "http://engine:8020")
    monkeypatch.setenv("DEVBRAIN_KEY_DIR", str(tmp_path))
    monkeypatch.setenv("BRAIN_SERVICE_TOKEN", "x")
    cfg = DevBrainConfig.from_env()
    assert (cfg.engine_url, cfg.key_dir, cfg.service_token) == ("http://engine:8020", tmp_path, "x")


@pytest.mark.asyncio
async def test_health_and_the_development_sign_in_list(tmp_path):
    async with client_for(create_app(config(tmp_path, Engine()))) as client:
        health = (await client.get("/health")).json()
        listed = await client.get("/brain/dev/people")
    people = listed.json()
    assert health["status"] == "ok" and health["service"] == "devbrain"
    assert "devbrain" in listed.headers["x-devbrain-development"]
    assert isinstance(people, list) and all({"id", "name", "title"} <= p.keys() for p in people)
    ids = {p["id"] for p in people}
    assert {"rania", "yusuf", "omar", "karim", "layla", "yousef", "nadia"} <= ids
    assert all("email" not in p for p in people)


@pytest.mark.asyncio
async def test_sign_in_refresh_by_cookie_and_sign_out_follow_brains_routes(tmp_path):
    async with client_for(create_app(config(tmp_path, Engine()))) as client:
        r = await client.post("/brain/dev/sign-in", json={"person": "rania"})
        pair = r.json()
        assert {"access_token", "expires_in"} <= pair.keys()
        legacy = await client.post("/brain/dev/sign-in", json={"person_id": "rania"})
        assert legacy.status_code == 200
        cookie = r.headers["set-cookie"]
        assert "brain_refresh=" in cookie and "HttpOnly" in cookie and "SameSite=lax" in cookie
        me = (await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {pair['access_token']}"})).json()
        assert me["id"] == "rania" and me["full_name"] == "Rania Aziz" and me["role"] == "cxo"

        renewed = await client.post("/api/v1/auth/refresh", json={})  # the cookie alone, body {}, as the app sends
        assert renewed.status_code == 200 and renewed.json()["access_token"] != pair["access_token"]
        # The cookie held the second sign-in's refresh token; renewing rotated it out.
        old = await client.post("/api/v1/auth/refresh", json={"refresh_token": legacy.json()["refresh_token"]})
        assert old.status_code == 401 and old.json()["detail"] == "Could not validate credentials"

        out = await client.delete("/api/v1/auth/session")
        assert out.status_code == 204
        client.cookies.clear()
        assert (await client.post("/api/v1/auth/refresh")).status_code == 401


@pytest.mark.asyncio
async def test_a_person_whose_access_is_off_cannot_sign_in_and_nobody_unknown_can(tmp_path):
    async with client_for(create_app(config(tmp_path, Engine()))) as client:
        assert (await client.post("/brain/dev/sign-in", json={"person": "sami"})).status_code == 403
        assert (await client.post("/brain/dev/sign-in", json={"person": "ghost"})).status_code == 404
        assert (await client.get("/api/v1/auth/me", headers={"Authorization": "Bearer made-up"})).status_code == 401


@pytest.mark.asyncio
async def test_the_forwarder_signs_a_token_the_engine_verifies_with_the_published_public_key(tmp_path):
    engine = Engine()
    async with client_for(create_app(config(tmp_path, engine))) as client:
        assert (await client.get("/brain/data/v1/boards")).status_code == 401
        pair = await sign_in(client, "karim")
        r = await client.get("/brain/data/v1/boards", headers={"Authorization": f"Bearer {pair['access_token']}"})
        refused = await client.get("/brain/data/v1/elsewhere",
                                   headers={"Authorization": f"Bearer {pair['access_token']}"})
    assert r.status_code == 200 and refused.status_code == 404
    sent = next(q for q in engine.requests if q.url.path == "/api/data/v1/boards")
    public = (tmp_path / "keys" / "public.pem").read_bytes()
    claims = jwt.decode(sent.headers["authorization"].removeprefix("Bearer "), public, algorithms=["EdDSA"],
                        audience="data-engine", issuer="brain")
    assert claims["sub"] == "karim" and claims["pth"] == "/api/data/v1/boards"
    assert claims["pos"] == [{"role": "hod", "at": "department", "ref": "dep-dev-delivery"}]
    route_list = next(q for q in engine.requests if q.url.path == "/internal/v1/routes")
    service = jwt.decode(route_list.headers["authorization"].removeprefix("Bearer "), public, algorithms=["EdDSA"],
                         audience="data-engine-internal", issuer="brain")
    assert service["sub"] == "service:brain"


@pytest.mark.asyncio
async def test_the_integration_api_is_served_with_the_service_credential(tmp_path):
    async with client_for(create_app(config(tmp_path, Engine()))) as client:
        assert (await client.get("/internal/data/v1/org")).status_code == 401
        r = await client.get("/internal/data/v1/org", headers={"Authorization": "Bearer svc-token"})
    assert r.status_code == 200 and r.json()["companies"]


EVENT = {"id": "evt_1", "type": "signal.escalated", "at": "2026-12-15T06:10:00Z", "to": ["rania"],
         "object": {"type": "signal", "id": "sig-1"}, "text": "Tréppan Tower collections below plan",
         "link": "/data/lens/sig-1", "channels": ["app"], "bundle": True}


@pytest.mark.asyncio
async def test_the_outbox_lands_in_the_notification_log_once_and_a_bad_event_is_not_acknowledged(tmp_path):
    engine = Engine()
    engine.outbox = [EVENT, {**EVENT, "id": "evt_2", "text": "Collections at 78%"}, {"id": "evt_3"}]
    app = create_app(config(tmp_path, engine))
    poller = app.state.poller
    assert await poller.poll_once() == 1
    assert engine.acked == ["evt_1"]
    assert await poller.poll_once() == 1  # claimed again: delivered as a duplicate, acknowledged again
    assert [n["id"] for n in app.state.store.notifications_for("rania")] == ["evt_1"]
    async with client_for(app) as client:
        pair = await sign_in(client, "rania")
        log = (await client.get("/brain/dev/notifications",
                                headers={"Authorization": f"Bearer {pair['access_token']}"})).json()
    assert [n["id"] for n in log["items"]] == ["evt_1"]


@pytest.mark.asyncio
async def test_the_owner_marks_a_raised_task_done_on_the_development_board(tmp_path):
    async with client_for(create_app(config(tmp_path, Engine()))) as client:
        task = (await client.post("/internal/data/v1/tasks", headers={
            "Authorization": "Bearer svc-token", "X-Acting-Person": "rania", "Idempotency-Key": "k"}, json={
            "link_id": "lnk-1", "project_id": "prj-trt", "owner_id": "layla", "due_date": "2027-01-15",
            "title": "Bring Tréppan Tower collections back to plan"})).json()
        layla = await sign_in(client, "layla")
        hana = await sign_in(client, "hana")
        mine = (await client.get("/brain/dev/tasks", headers={"Authorization": f"Bearer {layla['access_token']}"})).json()
        refused = await client.post(f"/brain/dev/tasks/{task['id']}/status", json={"status": "done"},
                                    headers={"Authorization": f"Bearer {hana['access_token']}"})
        done = await client.post(f"/brain/dev/tasks/{task['id']}/status", json={"status": "done"},
                                 headers={"Authorization": f"Bearer {layla['access_token']}"})
    assert [t["id"] for t in mine["items"]] == [task["id"]]
    assert refused.status_code == 403 and done.json()["status"] == "done"
