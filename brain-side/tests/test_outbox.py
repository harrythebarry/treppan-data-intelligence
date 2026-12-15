from __future__ import annotations

import asyncio
import json

import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from data_proxy import DataProxySettings, OutboxPoller, TokenSigner


class Outbox(httpx.AsyncBaseTransport):
    def __init__(self, batches: list[list[dict]]) -> None:
        self.batches = batches
        self.acked: list[list[str]] = []
        self.down = False

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        if self.down:
            raise httpx.ConnectError("down", request=request)
        await request.aread()
        if request.url.path.endswith(":claim"):
            return httpx.Response(200, json={"items": self.batches.pop(0) if self.batches else []})
        self.acked.append(json.loads(request.content)["ids"])
        return httpx.Response(200, json={})


def poller(engine: Outbox, delivered: list[str], fail: set[str] = frozenset()) -> OutboxPoller:
    async def deliver(event: dict) -> None:
        if event["id"] in fail:
            raise RuntimeError("delivery failed")
        delivered.append(event["id"])

    return OutboxPoller(deliver=deliver, signer=TokenSigner(Ed25519PrivateKey.generate()),
                        settings=DataProxySettings(engine_url="http://engine"),
                        client=httpx.AsyncClient(transport=engine), batch=10, interval_seconds=0.01)


@pytest.mark.asyncio
async def test_delivered_events_are_acknowledged_and_a_failed_one_is_left_for_next_time():
    engine, delivered = Outbox([[{"id": "a"}, {"id": "b"}, {"id": "c"}, {"no": "id"}]]), []
    assert await poller(engine, delivered, fail={"b"}).poll_once() == 2
    assert delivered == ["a", "c"] and engine.acked == [["a", "c"]]


@pytest.mark.asyncio
async def test_nothing_claimed_sends_no_acknowledgement():
    engine = Outbox([[]])
    assert await poller(engine, []).poll_once() == 0
    assert engine.acked == []


@pytest.mark.asyncio
async def test_the_loop_survives_an_engine_that_is_down_and_stops_when_told():
    engine, delivered = Outbox([[{"id": "a"}]]), []
    engine.down = True
    stop = asyncio.Event()
    p = poller(engine, delivered)
    task = asyncio.create_task(p.run(stop))
    await asyncio.sleep(0.05)
    engine.down = False
    await asyncio.sleep(0.05)
    stop.set()
    await asyncio.wait_for(task, 1)
    assert delivered == ["a"]
