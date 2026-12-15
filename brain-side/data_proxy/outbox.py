"""Brain's outbox poller: claims the engine's events and hands each to Brain's notification delivery.

ARCHITECTURE section 8. The engine writes events to `di.outbox` in the same transaction as the change; Brain claims
them (`POST /internal/v1/outbox:claim`), delivers, and acknowledges (`POST /internal/v1/outbox:ack`). Each event has
a stable id, and `deliver` must ignore a repeat, because an event whose acknowledgement was lost is claimed again.
An event that fails to deliver is not acknowledged; the engine offers it again when its claim lapses.

Run it on one Brain backend per engine database, like Brain's other pollers.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from typing import Any

import httpx

from .settings import DataProxySettings
from .token import TokenSigner

log = logging.getLogger(__name__)

CLAIM_PATH = "/internal/v1/outbox:claim"
ACK_PATH = "/internal/v1/outbox:ack"
Deliver = Callable[[dict[str, Any]], Awaitable[Any]]


def _events(payload: Any) -> list[dict[str, Any]]:
    if isinstance(payload, list):
        items = payload
    elif isinstance(payload, dict):
        items = payload.get("items", payload.get("events", []))
    else:
        items = []
    return [e for e in items if isinstance(e, dict) and isinstance(e.get("id"), str)]


class OutboxPoller:
    def __init__(self, *, deliver: Deliver, signer: TokenSigner, settings: DataProxySettings,
                 client: httpx.AsyncClient, batch: int = 50, interval_seconds: float = 5.0) -> None:
        self._deliver = deliver
        self._signer = signer
        self._settings = settings
        self._client = client
        self._batch = batch
        self._interval = interval_seconds

    async def _post(self, path: str, body: dict[str, Any]) -> httpx.Response:
        token = self._signer.service_token(method="POST", path=path)
        response = await self._client.post(
            self._settings.engine_url.rstrip("/") + path, json=body,
            headers={"Authorization": f"Bearer {token}", "Accept": "application/json"},
            timeout=httpx.Timeout(self._settings.read_timeout_seconds,
                                  connect=self._settings.connect_timeout_seconds),
        )
        response.raise_for_status()
        return response

    async def poll_once(self) -> int:
        """Claim one batch, deliver it, acknowledge what was delivered. Returns how many were acknowledged."""
        claimed = _events((await self._post(CLAIM_PATH, {"limit": self._batch})).json())
        delivered: list[str] = []
        for event in claimed:
            try:
                await self._deliver(event)
                delivered.append(event["id"])
            except Exception as error:  # one bad event must not hold up the rest
                log.warning("data_outbox_delivery_failed",
                            extra={"event_id": event["id"], "event_type": event.get("type"),
                                   "error": type(error).__name__})
        if delivered:
            await self._post(ACK_PATH, {"ids": delivered})
        if claimed:
            log.info("data_outbox_polled", extra={"claimed": len(claimed), "acknowledged": len(delivered)})
        return len(delivered)

    async def run(self, stop: asyncio.Event) -> None:
        """Poll until `stop` is set. An engine that is down is logged and asked again next round."""
        while not stop.is_set():
            try:
                busy = await self.poll_once() >= self._batch
            except httpx.HTTPError as error:
                log.warning("data_outbox_unreachable", extra={"error": type(error).__name__})
                busy = False
            if busy:
                continue
            try:
                await asyncio.wait_for(stop.wait(), timeout=self._interval)
            except TimeoutError:
                pass
