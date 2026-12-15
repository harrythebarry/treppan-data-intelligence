from __future__ import annotations

import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from data_proxy.routes import RouteListSource, RouteListUnavailable, parse_route_list
from data_proxy.settings import DataProxySettings
from data_proxy.token import TokenSigner

LIST = {
    "contract": "1",
    "routes": [
        {"methods": ["GET", "POST"], "path": "/api/data/v1/boards"},
        {"methods": ["GET", "PATCH", "DELETE"], "path": "/api/data/v1/boards/{board_id}"},
        {"methods": ["POST"], "path": "/api/data/v1/boards/{board_id}:restore"},
        {"methods": ["GET"], "path": "/api/data/v1/boards/templates"},
        {"methods": ["POST"], "path": "/api/data/v1/ask", "stream": True, "job": True},
        {"methods": ["GET"], "path": "/api/v1/files/{name:path}"},
        {"method": "GET", "path": "/api/v1/finance/overview"},
        {"methods": ["POST"], "path": "/internal/v1/outbox:claim"},
        {"methods": ["GET"], "path": "/api/data/v1/hidden", "forward": False},
        {"methods": ["GET"], "path": "/health"},
        "not a route",
    ],
}


def test_listed_routes_match_by_method_and_template():
    routes = parse_route_list(LIST)
    assert routes.match("get", "/api/data/v1/boards/b-1").path == "/api/data/v1/boards/{board_id}"
    assert routes.match("DELETE", "/api/data/v1/boards/b-1") is not None
    assert routes.match("PUT", "/api/data/v1/boards/b-1") is None
    assert routes.match("GET", "/api/data/v1/boards/b-1/extra") is None
    assert routes.match("GET", "/api/v1/finance/overview") is not None
    assert routes.match("GET", "/api/v1/files/a/b/c.csv").path == "/api/v1/files/{name:path}"


def test_the_most_specific_template_wins():
    routes = parse_route_list(LIST)
    assert routes.match("GET", "/api/data/v1/boards/templates").path == "/api/data/v1/boards/templates"
    assert routes.match("POST", "/api/data/v1/boards/b-1:restore").path == "/api/data/v1/boards/{board_id}:restore"


def test_only_the_two_api_bases_are_ever_forwarded_whatever_the_list_says():
    routes = parse_route_list(LIST)
    assert routes.match("POST", "/internal/v1/outbox:claim") is None
    assert routes.match("GET", "/health") is None
    assert routes.match("GET", "/api/data/v1/hidden") is None
    assert all(r.path.startswith(("/api/data/v1/", "/api/v1/")) for r in routes.routes)


def test_a_path_that_climbs_out_is_refused():
    routes = parse_route_list(LIST)
    assert routes.match("GET", "/api/v1/files/../../internal/v1/routes") is None


def test_stream_and_job_flags_are_read():
    ask = parse_route_list(LIST).match("POST", "/api/data/v1/ask")
    assert ask.stream and ask.job


def test_the_kernels_shape_is_read_items_with_one_method_each():
    routes = parse_route_list({"items": [
        {"method": "GET", "path": "/api/data/v1/boards", "access": "part:boards"},
        {"method": "POST", "path": "/api/data/v1/boards", "access": "part:boards"},
    ]})
    assert routes.match("POST", "/api/data/v1/boards") is not None and len(routes) == 2


def test_a_malformed_answer_is_an_error():
    with pytest.raises(ValueError):
        parse_route_list({"other": []})
    with pytest.raises(ValueError):
        parse_route_list([])


class ListEngine(httpx.AsyncBaseTransport):
    """Answers the route list, or fails, as the test says; records the Authorization it was sent."""

    def __init__(self) -> None:
        self.calls: list[httpx.Request] = []
        self.down = False

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        self.calls.append(request)
        if self.down:
            raise httpx.ConnectError("refused", request=request)
        return httpx.Response(200, json=LIST)


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


SETTINGS = DataProxySettings(engine_url="http://engine", route_list_ttl_seconds=60, route_list_max_stale_seconds=300)


@pytest.mark.asyncio
async def test_the_list_is_fetched_with_a_service_token_cached_then_kept_while_the_engine_is_briefly_down():
    engine, clock = ListEngine(), Clock()
    sign = TokenSigner(Ed25519PrivateKey.generate())
    source = RouteListSource(clock=clock)
    async with httpx.AsyncClient(transport=engine) as client:
        first = await source.get(client, sign, SETTINGS)
        assert len(engine.calls) == 1
        assert engine.calls[0].url.path == "/internal/v1/routes"
        assert engine.calls[0].headers["authorization"].startswith("Bearer ")
        clock.now += 30
        assert await source.get(client, sign, SETTINGS) is first
        assert len(engine.calls) == 1

        engine.down = True
        clock.now += 60
        assert await source.get(client, sign, SETTINGS) is first  # stale, within the allowance
        clock.now += 400
        with pytest.raises(RouteListUnavailable):
            await source.get(client, sign, SETTINGS)  # fail closed


@pytest.mark.asyncio
async def test_with_no_list_ever_read_nothing_is_forwarded():
    engine = ListEngine()
    engine.down = True
    async with httpx.AsyncClient(transport=engine) as client:
        with pytest.raises(RouteListUnavailable):
            await RouteListSource().get(client, TokenSigner(Ed25519PrivateKey.generate()), SETTINGS)
