"""The Data forwarder: the browser's Data Intelligence calls, passed to the data engine as the signed-in person.

Routes (mounted by Brain at `prefix`, default `/brain/data`):

    ANY {prefix}/v1/{path}         -> engine /api/data/v1/{path}   (the product API)
    ANY {prefix}/engine/v1/{path}  -> engine /api/v1/{path}        (the engine API)

Auth: Brain's own sign-in (`current_user`, the last dependency). Brain does not decide what the person may see: it
signs a 60-second person token (ARCHITECTURE section 3.1) bound to this method and engine path, and the engine
derives access from it. Brain refuses, before the engine is asked:

- a route not on the engine's route list (404 `not_found`), or any call while the list cannot be read (503);
- a person `claims_for` does not know (403 `forbidden`);
- a person over their limits (429 `data_unavailable`, with `Retry-After`);
- a body over `max_body_bytes` (413 `invalid`).

Forwarded: method, query string, body, `Content-Type`, `Accept`, `Accept-Language`, `Idempotency-Key`, `If-Match`,
`X-Data-Preview-As` and `X-Request-ID`. Not forwarded: cookies, Brain's own `Authorization`, anything else.
The answer is streamed back as it arrives. A call that never reached the engine is retried once when it is a read
or carries an `Idempotency-Key`; a write without one is never retried. An engine that is down or slow answers 503
`data_unavailable` within the connect or read timeout.
"""

from __future__ import annotations

import inspect
import logging
import time
from collections.abc import Awaitable, Callable
from typing import Any, TypeVar
from urllib.parse import quote

import httpx
from fastapi import APIRouter, Depends, Request
from fastapi.responses import Response, StreamingResponse
from starlette.background import BackgroundTask

from .limits import PersonLimiter, Refusal
from .problems import problem, unavailable
from .routes import ENGINE_BASE, PRODUCT_BASE, RouteListSource, RouteListUnavailable
from .settings import DataProxySettings
from .token import PersonClaims, TokenSigner

log = logging.getLogger(__name__)

T = TypeVar("T")
Provider = T | Callable[[Request], T]
ClaimsFor = Callable[[Any], PersonClaims | None | Awaitable[PersonClaims | None]]

METHODS = ["GET", "POST", "PUT", "PATCH", "DELETE"]
SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})
REQUEST_HEADERS = ("content-type", "accept", "accept-language", "idempotency-key", "if-match",
                   "x-data-preview-as", "x-request-id")
RESPONSE_HEADERS = ("content-type", "content-disposition", "cache-control", "etag",
                    "location", "retry-after", "x-request-id", "x-total-count", "x-data-contract")
STREAM_TYPES = ("text/event-stream", "application/x-ndjson")
_PATH_SAFE = "/:@!$&'()*+,;=-._~"


def _resolve(value: Any, request: Request) -> Any:
    return value(request) if callable(value) else value


async def _maybe_await(value: Any) -> Any:
    return await value if inspect.isawaitable(value) else value


def build_data_proxy_router(
    *,
    current_user: Callable[..., Any],
    claims_for: ClaimsFor,
    signer: Provider[TokenSigner],
    settings: Provider[DataProxySettings],
    client: Provider[httpx.AsyncClient],
    prefix: str = "/brain/data",
    routes: RouteListSource | None = None,
    limiter: PersonLimiter | None = None,
) -> APIRouter:
    """The forwarder, built from Brain's own pieces so this package imports nothing from Brain.

    `current_user` is Brain's sign-in dependency. `claims_for(user)` gives the person's id (their task-engine account
    id), name, title, positions and permissions, or None for nobody (sync or async). `signer`, `settings` and `client`
    are instances or functions of the request (to read them from `app.state` after the lifespan built them).
    """
    route_source = routes or RouteListSource()
    limiters: dict[int, PersonLimiter] = {}
    router = APIRouter(prefix=prefix, tags=["data"])

    def limiter_for(cfg: DataProxySettings) -> PersonLimiter:
        if limiter is not None:
            return limiter
        key = id(cfg)
        if key not in limiters:
            limiters[key] = PersonLimiter(per_minute=cfg.requests_per_minute, max_in_flight=cfg.max_in_flight,
                                          max_jobs=cfg.max_jobs)
        return limiters[key]

    async def forward(request: Request, base: str, rest: str, user: Any) -> Response:
        started = time.monotonic()
        cfg: DataProxySettings = _resolve(settings, request)
        sign: TokenSigner = _resolve(signer, request)
        http: httpx.AsyncClient = _resolve(client, request)
        method = request.method.upper()
        engine_path = f"{base}/{rest}"

        person = await _maybe_await(claims_for(user))
        if person is None:
            return problem(403, "forbidden", "No data access", "Brain does not know you as a person with data access.")

        try:
            listed = await route_source.get(http, sign, cfg)
        except RouteListUnavailable:
            log.warning("data_proxy_route_list_unavailable", extra={"person": person.id})
            return unavailable()
        route = listed.match(method, engine_path)
        if route is None:
            log.info("data_proxy_route_refused", extra={"person": person.id, "method": method})
            return problem(404, "not_found", "Not found", "This address is not part of the Data API.")

        length = request.headers.get("content-length")
        if length is not None and length.isdigit() and int(length) > cfg.max_body_bytes:
            return problem(413, "invalid", "Too large", "The request body is larger than the Data API accepts.")
        body = await request.body()
        if len(body) > cfg.max_body_bytes:
            return problem(413, "invalid", "Too large", "The request body is larger than the Data API accepts.")

        ticket = limiter_for(cfg).acquire(person.id, job=route.job)
        if isinstance(ticket, Refusal):
            log.info("data_proxy_limited", extra={"person": person.id, "reason": ticket.reason, "route": route.path})
            return problem(429, "data_unavailable", "Too many requests",
                           "Too many Data requests at once. Try again in a moment.",
                           headers={"Retry-After": str(ticket.retry_after)})

        streaming = route.stream or any(t in request.headers.get("accept", "") for t in STREAM_TYPES)
        timeout = httpx.Timeout(
            connect=cfg.connect_timeout_seconds,
            read=cfg.stream_read_timeout_seconds if streaming else cfg.read_timeout_seconds,
            write=cfg.read_timeout_seconds,
            pool=cfg.connect_timeout_seconds,
        )
        url = cfg.engine_url.rstrip("/") + quote(engine_path, safe=_PATH_SAFE)
        query = request.scope.get("query_string", b"")
        if query:
            url += "?" + query.decode("latin-1")
        passed = {h: request.headers[h] for h in REQUEST_HEADERS if h in request.headers}
        retry_allowed = method in SAFE_METHODS or "idempotency-key" in passed

        upstream: httpx.Response | None = None
        try:
            for attempt in (1, 2):
                headers = {**passed, "Authorization": f"Bearer {sign.person_token(person, method=method, path=engine_path)}"}
                outgoing = http.build_request(method, url, headers=headers, content=body or None, timeout=timeout)
                try:
                    upstream = await http.send(outgoing, stream=True)
                    break
                except (httpx.ConnectError, httpx.ConnectTimeout) as error:
                    if attempt == 1 and retry_allowed:
                        continue
                    raise error
        except httpx.HTTPError as error:
            ticket.release()
            log.warning("data_proxy_engine_unreachable",
                        extra={"person": person.id, "route": route.path, "error": type(error).__name__})
            return unavailable()
        except BaseException:
            ticket.release()
            raise

        assert upstream is not None
        if upstream.status_code == 401:
            # The engine refused Brain's own token: a key or clock problem on the server side. Passing a 401 on
            # would make the browser renew its Brain session and loop, so it is a 502 here.
            await upstream.aclose()
            ticket.release()
            log.error("data_proxy_token_refused", extra={"person": person.id, "route": route.path})
            return problem(502, "data_unavailable", "Data unavailable",
                           "The data engine did not accept Brain's credentials.")

        out_headers = {h: upstream.headers[h] for h in RESPONSE_HEADERS if h in upstream.headers}
        log.info("data_proxy_forwarded", extra={
            "person": person.id, "method": method, "route": route.path, "status": upstream.status_code,
            "ms": int((time.monotonic() - started) * 1000)})

        async def relay():
            try:
                async for chunk in upstream.aiter_bytes():  # decoded, so Content-Encoding is not passed on
                    yield chunk
            except httpx.HTTPError as error:
                log.warning("data_proxy_stream_broken", extra={"person": person.id, "route": route.path,
                                                                "error": type(error).__name__})
            finally:
                await upstream.aclose()
                ticket.release()

        async def close() -> None:
            await upstream.aclose()
            ticket.release()

        return StreamingResponse(relay(), status_code=upstream.status_code, headers=out_headers,
                                 background=BackgroundTask(close))

    description = (
        "Forwards a Data Intelligence call to the data engine as the signed-in person, if the engine lists the "
        "route. Errors are `application/problem+json` with the app's codes."
    )

    @router.api_route("/v1/{rest:path}", methods=METHODS, summary="Forward to the Data product API",
                      response_description="The engine's answer, streamed through", description=description,
                      include_in_schema=False)
    async def forward_product(request: Request, rest: str, user: Any = Depends(current_user)) -> Response:
        return await forward(request, PRODUCT_BASE, rest, user)

    @router.api_route("/engine/v1/{rest:path}", methods=METHODS, summary="Forward to the data engine API",
                      response_description="The engine's answer, streamed through", description=description,
                      include_in_schema=False)
    async def forward_engine(request: Request, rest: str, user: Any = Depends(current_user)) -> Response:
        return await forward(request, ENGINE_BASE, rest, user)

    return router
