"""Which engine routes Brain forwards: read from the engine's own route list, so it cannot drift.

The engine serves its list at `GET /internal/v1/routes` (contract: `docs/contracts/forwarded-routes.md`):

    {"items": [{"method": "GET", "path": "/api/data/v1/boards/{board_id}", "access": "...",
                "stream": false, "job": false}, ...]}

`methods: [...]` is read as well as `method`, and `routes` as well as `items`; `stream` and `job` are optional
(false when absent); an entry with `forward: false` is skipped.

Only routes under `/api/data/v1/` and `/api/v1/` are ever forwarded, whatever the list says. The list is cached
for `route_list_ttl_seconds`; when the engine cannot be asked, the last good list is used for at most
`route_list_max_stale_seconds` more, then nothing is forwarded (fail closed).
"""

from __future__ import annotations

import asyncio
import re
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass

import httpx

from .settings import DataProxySettings
from .token import TokenSigner

ROUTE_LIST_PATH = "/internal/v1/routes"
PRODUCT_BASE = "/api/data/v1"
ENGINE_BASE = "/api/v1"
FORWARDABLE_BASES = (PRODUCT_BASE + "/", ENGINE_BASE + "/")
_PARAM = re.compile(r"\{([A-Za-z_][A-Za-z0-9_]*)(?::([A-Za-z]+))?\}")


class RouteListUnavailable(Exception):
    """The engine's route list could not be read, and no recent copy is held."""


@dataclass(frozen=True)
class ForwardedRoute:
    method: str
    path: str
    stream: bool = False
    job: bool = False

    @property
    def literal_length(self) -> int:
        return len(_PARAM.sub("", self.path))


def _template_regex(template: str) -> re.Pattern[str]:
    out, last = [], 0
    for m in _PARAM.finditer(template):
        out.append(re.escape(template[last:m.start()]))
        out.append(".+" if m.group(2) == "path" else "[^/]+")
        last = m.end()
    out.append(re.escape(template[last:]))
    return re.compile("^" + "".join(out) + "$")


class RouteList:
    def __init__(self, routes: Iterable[ForwardedRoute], contract: str | None = None) -> None:
        self.routes = tuple(r for r in routes if r.path.startswith(FORWARDABLE_BASES))
        self.contract = contract
        self._compiled = [(r, _template_regex(r.path)) for r in self.routes]

    def __len__(self) -> int:
        return len(self.routes)

    def match(self, method: str, path: str) -> ForwardedRoute | None:
        """The listed route for this call, the most specific when several templates fit; None when not listed."""
        if not path.startswith(FORWARDABLE_BASES) or "/../" in path or path.endswith("/.."):
            return None
        method = method.upper()
        fits = [r for r, rx in self._compiled if r.method == method and rx.match(path)]
        if not fits:
            return None
        return max(fits, key=lambda r: r.literal_length)


def parse_route_list(payload: object) -> RouteList:
    """Read the engine's answer. A malformed entry is skipped; a malformed answer is an error."""
    entries = payload.get("routes", payload.get("items")) if isinstance(payload, dict) else None
    if not isinstance(entries, list):
        raise ValueError("the engine's route list must be an object with an 'items' (or 'routes') list")
    out: list[ForwardedRoute] = []
    for entry in entries:
        if not isinstance(entry, dict) or not isinstance(entry.get("path"), str):
            continue
        if entry.get("forward") is False:
            continue
        methods = entry.get("methods") or ([entry["method"]] if isinstance(entry.get("method"), str) else [])
        for method in methods:
            if isinstance(method, str) and method.upper() != "HEAD":
                out.append(ForwardedRoute(method=method.upper(), path=entry["path"],
                                          stream=bool(entry.get("stream")), job=bool(entry.get("job"))))
    contract = payload.get("contract")
    return RouteList(out, contract=str(contract) if contract is not None else None)


class RouteListSource:
    """Fetches and caches the route list. One per forwarder; safe under concurrent calls."""

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._list: RouteList | None = None
        self._fetched_at = 0.0
        self._lock = asyncio.Lock()

    def preload(self, routes: RouteList) -> None:
        """Hold a list without asking the engine (devbrain's tests; never Brain)."""
        self._list, self._fetched_at = routes, self._clock()

    async def get(self, client: httpx.AsyncClient, signer: TokenSigner, settings: DataProxySettings) -> RouteList:
        if self._list is not None and self._clock() - self._fetched_at < settings.route_list_ttl_seconds:
            return self._list
        async with self._lock:
            age = self._clock() - self._fetched_at
            if self._list is not None and age < settings.route_list_ttl_seconds:
                return self._list
            try:
                fresh = await fetch_route_list(client, signer, settings)
            except (httpx.HTTPError, ValueError) as error:
                if self._list is not None and age < settings.route_list_ttl_seconds + settings.route_list_max_stale_seconds:
                    return self._list
                raise RouteListUnavailable(str(error)) from error
            self._list, self._fetched_at = fresh, self._clock()
            return fresh


async def fetch_route_list(client: httpx.AsyncClient, signer: TokenSigner, settings: DataProxySettings) -> RouteList:
    token = signer.service_token(method="GET", path=ROUTE_LIST_PATH)
    response = await client.get(
        settings.engine_url.rstrip("/") + ROUTE_LIST_PATH,
        headers={"Authorization": f"Bearer {token}", "Accept": "application/json"},
        timeout=httpx.Timeout(settings.read_timeout_seconds, connect=settings.connect_timeout_seconds),
    )
    response.raise_for_status()
    return parse_route_list(response.json())
