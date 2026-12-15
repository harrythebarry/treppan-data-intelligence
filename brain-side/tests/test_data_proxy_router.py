from __future__ import annotations

from collections.abc import Callable

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi import FastAPI, Header, HTTPException
from httpx import ASGITransport, AsyncClient

from data_proxy import (
    DataProxySettings,
    PersonClaims,
    PersonLimiter,
    Position,
    RouteListSource,
    TokenSigner,
    build_data_proxy_router,
)

ROUTES = {
    "contract": "1",
    "routes": [
        {"methods": ["GET", "POST"], "path": "/api/data/v1/boards"},
        {"methods": ["GET", "PATCH", "DELETE"], "path": "/api/data/v1/boards/{board_id}"},
        {"methods": ["POST"], "path": "/api/data/v1/ask", "stream": True, "job": True},
        {"methods": ["GET"], "path": "/api/v1/finance/overview"},
    ],
}

PEOPLE = {
    "rania": PersonClaims(id="rania", name="Rania Aziz", title="CFO", positions=(Position("cfo", "group"),),
                          perms=frozenset({"data.finance:read"})),
}


class FakeEngine(httpx.AsyncBaseTransport):
    """The data engine as the forwarder sees it. `answer` decides each reply; `fail` raises before one."""

    def __init__(self) -> None:
        self.requests: list[httpx.Request] = []
        self.answer: Callable[[httpx.Request], httpx.Response] = lambda r: httpx.Response(200, json={"ok": True})
        self.fail: list[Exception] = []
        self.routes_down = False

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        if request.url.path == "/internal/v1/routes":
            if self.routes_down:
                raise httpx.ConnectError("down", request=request)
            return httpx.Response(200, json=ROUTES)
        self.requests.append(request)
        if self.fail:
            error = self.fail.pop(0)
            raise type(error)(str(error), request=request)
        await request.aread()
        return self.answer(request)


def current_user(x_test_person: str | None = Header(default=None)) -> str:
    """Stands in for Brain's get_current_user."""
    if not x_test_person:
        raise HTTPException(401, "Could not validate credentials")
    return x_test_person


def make(engine: FakeEngine, *, settings: DataProxySettings | None = None, limiter: PersonLimiter | None = None):
    key = Ed25519PrivateKey.generate()
    signer = TokenSigner(key)
    upstream = httpx.AsyncClient(transport=engine)
    app = FastAPI()
    app.include_router(build_data_proxy_router(
        current_user=current_user,
        claims_for=lambda user: PEOPLE.get(user),
        signer=signer,
        settings=settings or DataProxySettings(engine_url="http://engine"),
        client=lambda request: upstream,
        routes=RouteListSource(),
        limiter=limiter,
    ))
    return AsyncClient(transport=ASGITransport(app), base_url="http://test"), signer


def claims_of(request: httpx.Request, signer: TokenSigner) -> dict:
    token = request.headers["authorization"].removeprefix("Bearer ")
    return jwt.decode(token, signer.public_pem(), algorithms=["EdDSA"], audience="data-engine", issuer="brain")


AS_RANIA = {"X-Test-Person": "rania"}


@pytest.mark.asyncio
async def test_a_listed_read_is_forwarded_as_the_person_with_a_token_bound_to_the_engine_path():
    engine = FakeEngine()
    client, signer = make(engine)
    async with client:
        r = await client.get("/brain/data/v1/boards/b-1?view=compact&x=1",
                             headers={**AS_RANIA, "Cookie": "brain_refresh=secret", "Authorization": "Bearer brain",
                                      "X-Data-Preview-As": "hod", "X-Other": "dropped"})
    assert r.status_code == 200 and r.json() == {"ok": True}
    sent = engine.requests[0]
    assert sent.url.path == "/api/data/v1/boards/b-1" and sent.url.query == b"view=compact&x=1"
    assert "cookie" not in sent.headers and "x-other" not in sent.headers
    assert sent.headers["x-data-preview-as"] == "hod"
    claims = claims_of(sent, signer)
    assert claims["sub"] == "rania" and claims["mth"] == "GET" and claims["pth"] == "/api/data/v1/boards/b-1"
    assert claims["pos"] == [{"role": "cfo", "at": "group", "ref": None}]


@pytest.mark.asyncio
async def test_the_engine_api_base_maps_to_api_v1():
    engine = FakeEngine()
    client, signer = make(engine)
    async with client:
        r = await client.get("/brain/data/engine/v1/finance/overview", headers=AS_RANIA)
    assert r.status_code == 200
    assert engine.requests[0].url.path == "/api/v1/finance/overview"
    assert claims_of(engine.requests[0], signer)["pth"] == "/api/v1/finance/overview"


@pytest.mark.asyncio
async def test_writes_carry_body_idempotency_key_and_if_match():
    engine = FakeEngine()
    engine.answer = lambda r: httpx.Response(200, json={"seen": r.content.decode()}, headers={"ETag": '"3"'})
    client, _ = make(engine)
    async with client:
        r = await client.patch("/brain/data/v1/boards/b-1", json={"name": "Cash"},
                               headers={**AS_RANIA, "Idempotency-Key": "k-1", "If-Match": "2"})
    sent = engine.requests[0]
    assert sent.method == "PATCH" and sent.headers["idempotency-key"] == "k-1" and sent.headers["if-match"] == "2"
    assert r.json() == {"seen": '{"name":"Cash"}'} and r.headers["etag"] == '"3"'


@pytest.mark.asyncio
async def test_an_encoded_path_is_signed_decoded_and_sent_encoded():
    engine = FakeEngine()
    client, signer = make(engine)
    async with client:
        await client.get("/brain/data/v1/boards/a%20b", headers=AS_RANIA)
    assert engine.requests[0].url.raw_path == b"/api/data/v1/boards/a%20b"
    assert claims_of(engine.requests[0], signer)["pth"] == "/api/data/v1/boards/a b"


@pytest.mark.asyncio
async def test_a_route_not_on_the_list_is_refused_without_asking_the_engine():
    engine = FakeEngine()
    client, _ = make(engine)
    async with client:
        for method, path in (("GET", "/brain/data/v1/secret"), ("PUT", "/brain/data/v1/boards/b-1"),
                             ("GET", "/brain/data/engine/v1/admin/reset")):
            r = await client.request(method, path, headers=AS_RANIA)
            assert r.status_code == 404
            assert r.headers["content-type"] == "application/problem+json" and r.json()["code"] == "not_found"
    assert engine.requests == []


@pytest.mark.asyncio
async def test_nobody_signed_in_gets_brains_401_and_an_unknown_person_a_403():
    engine = FakeEngine()
    client, _ = make(engine)
    async with client:
        assert (await client.get("/brain/data/v1/boards")).status_code == 401
        r = await client.get("/brain/data/v1/boards", headers={"X-Test-Person": "stranger"})
    assert r.status_code == 403 and r.json()["code"] == "forbidden"
    assert engine.requests == []


@pytest.mark.asyncio
async def test_with_no_route_list_nothing_is_forwarded():
    engine = FakeEngine()
    engine.routes_down = True
    client, _ = make(engine)
    async with client:
        r = await client.get("/brain/data/v1/boards", headers=AS_RANIA)
    assert r.status_code == 503 and r.json()["code"] == "data_unavailable"
    assert engine.requests == []


@pytest.mark.asyncio
async def test_an_engine_that_is_down_answers_data_unavailable_as_problem_json():
    engine = FakeEngine()
    engine.fail = [httpx.ConnectError("down"), httpx.ConnectError("down")]
    client, _ = make(engine)
    async with client:
        r = await client.get("/brain/data/v1/boards", headers=AS_RANIA)
    assert r.status_code == 503 and r.headers["content-type"] == "application/problem+json"
    assert r.json()["code"] == "data_unavailable" and r.headers["retry-after"]


@pytest.mark.asyncio
async def test_a_slow_engine_answers_data_unavailable_and_is_not_retried():
    engine = FakeEngine()
    engine.fail = [httpx.ReadTimeout("slow")]
    client, _ = make(engine)
    async with client:
        r = await client.get("/brain/data/v1/boards", headers=AS_RANIA)
    assert r.status_code == 503 and len(engine.requests) == 1


@pytest.mark.asyncio
async def test_a_read_that_never_arrived_is_retried_once_with_a_fresh_token():
    engine = FakeEngine()
    engine.fail = [httpx.ConnectError("blip")]
    client, signer = make(engine)
    async with client:
        r = await client.get("/brain/data/v1/boards", headers=AS_RANIA)
    assert r.status_code == 200 and len(engine.requests) == 2
    assert claims_of(engine.requests[0], signer)["jti"] != claims_of(engine.requests[1], signer)["jti"]


@pytest.mark.asyncio
async def test_a_write_without_an_idempotency_key_is_never_retried():
    engine = FakeEngine()
    engine.fail = [httpx.ConnectError("blip")]
    client, _ = make(engine)
    async with client:
        r = await client.post("/brain/data/v1/boards", json={}, headers=AS_RANIA)
    assert r.status_code == 503 and len(engine.requests) == 1


@pytest.mark.asyncio
async def test_a_write_with_an_idempotency_key_is_retried_once():
    engine = FakeEngine()
    engine.fail = [httpx.ConnectError("blip")]
    client, _ = make(engine)
    async with client:
        r = await client.post("/brain/data/v1/boards", json={}, headers={**AS_RANIA, "Idempotency-Key": "k"})
    assert r.status_code == 200 and len(engine.requests) == 2


@pytest.mark.asyncio
async def test_the_engines_problems_pass_through_unchanged():
    engine = FakeEngine()
    body = {"code": "version_conflict", "title": "Changed", "current": {"version": 4}}
    engine.answer = lambda r: httpx.Response(409, json=body, headers={"Content-Type": "application/problem+json"})
    client, _ = make(engine)
    async with client:
        r = await client.patch("/brain/data/v1/boards/b-1", json={}, headers={**AS_RANIA, "If-Match": "3"})
    assert r.status_code == 409 and r.json() == body and r.headers["content-type"] == "application/problem+json"


@pytest.mark.asyncio
async def test_the_engine_refusing_brains_token_is_not_passed_on_as_a_sign_in_problem():
    engine = FakeEngine()
    engine.answer = lambda r: httpx.Response(401, json={"code": "unauthenticated"})
    client, _ = make(engine)
    async with client:
        r = await client.get("/brain/data/v1/boards", headers=AS_RANIA)
    assert r.status_code == 502 and r.json()["code"] == "data_unavailable"


@pytest.mark.asyncio
async def test_a_stream_is_relayed_chunk_by_chunk():
    engine = FakeEngine()
    chunks = [b'{"t":"a"}\n', b'{"t":"b"}\n']

    async def body():
        for c in chunks:
            yield c

    engine.answer = lambda r: httpx.Response(200, content=body(), headers={"Content-Type": "application/x-ndjson"})
    client, _ = make(engine)
    async with client:
        async with client.stream("POST", "/brain/data/v1/ask", json={"q": "cash"},
                                 headers={**AS_RANIA, "Idempotency-Key": "k"}) as r:
            got = [c async for c in r.aiter_bytes()]
    assert b"".join(got) == b"".join(chunks) and r.headers["content-type"] == "application/x-ndjson"


@pytest.mark.asyncio
async def test_a_person_over_the_rate_is_refused_and_calls_are_released_when_answered():
    engine = FakeEngine()
    limiter = PersonLimiter(per_minute=2, max_in_flight=5, max_jobs=1)
    client, _ = make(engine, limiter=limiter)
    async with client:
        assert (await client.get("/brain/data/v1/boards", headers=AS_RANIA)).status_code == 200
        assert (await client.get("/brain/data/v1/boards", headers=AS_RANIA)).status_code == 200
        r = await client.get("/brain/data/v1/boards", headers=AS_RANIA)
    assert r.status_code == 429 and r.json()["code"] == "data_unavailable" and int(r.headers["retry-after"]) >= 1
    assert limiter.running("rania") == (0, 0)
    assert len(engine.requests) == 2


@pytest.mark.asyncio
async def test_a_body_over_the_limit_is_refused():
    engine = FakeEngine()
    client, _ = make(engine, settings=DataProxySettings(engine_url="http://engine", max_body_bytes=10))
    async with client:
        r = await client.post("/brain/data/v1/boards", content=b"x" * 50, headers=AS_RANIA)
    assert r.status_code == 413 and engine.requests == []


def test_jobs_and_calls_at_once_are_limited_per_person():
    limiter = PersonLimiter(per_minute=100, max_in_flight=2, max_jobs=1)
    job = limiter.acquire("p", job=True)
    assert not hasattr(limiter.acquire("p", job=True), "release")  # a second job is refused
    other = limiter.acquire("p")
    assert not hasattr(limiter.acquire("p"), "release")  # two running already
    assert hasattr(limiter.acquire("q", job=True), "release")  # someone else is not held up
    job.release()
    job.release()  # twice is harmless
    other.release()
    assert limiter.running("p") == (0, 0)
