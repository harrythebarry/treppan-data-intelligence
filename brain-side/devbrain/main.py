"""devbrain: a small stand-in for Brain, for local runs and CI. Port 8021. `uvicorn devbrain.main:app`.

It serves the same contracts as Brain (decision D10): Brain's session routes, the Data forwarder at `/brain/data`,
the integration API at `/internal/data/v1`, and the outbox poller against the engine. People, roles and the
organisation come from `seed.yaml`; tasks and the notification log are SQLite. Nothing is sent to anybody.

    GET  /health                       liveness, the engine it forwards to, the signing key id
    (auth)      see devbrain/auth.py   /api/v1/auth/refresh|session|me, /brain/dev/people, /brain/dev/sign-in
    ANY  /brain/data/v1/...            forwarded to the engine's /api/data/v1/...
    ANY  /brain/data/engine/v1/...     forwarded to the engine's /api/v1/...
    *    /internal/data/v1/...         the integration API (Bearer BRAIN_SERVICE_TOKEN)
    GET  /brain/dev/tasks              development: tasks I own, raised or watch
    POST /brain/dev/tasks/{id}/status  development: the owner marks a task done or reopens it
    GET  /brain/dev/notifications      development: my notification log
    GET  /brain/dev/mappings           development: Brain ids to data businesses and project codes
"""

# No `from __future__ import annotations` here: the routes' dependencies are made inside the factory, and FastAPI
# must see their annotations as objects, not strings it cannot resolve outside the factory.

import asyncio
import contextlib
import logging
from collections.abc import AsyncIterator
from typing import Annotated, Literal

import httpx
from fastapi import Depends, FastAPI, HTTPException
from pydantic import BaseModel

from data_proxy import DataProxySettings, OutboxPoller, build_data_proxy_router
from integration_api import IntegrationError, Invalid, build_integration_router, has_figure
from integration_api.schemas import NotificationRequest

from .auth import Sessions, build_auth
from .keys import ensure_keys
from .seed import SEED_FILE, SeedPerson, load_seed
from .services import DevBrainServices
from .settings import DevBrainConfig
from .store import Store

log = logging.getLogger("devbrain")


class StatusRequest(BaseModel):
    status: Literal["open", "in_progress", "done", "cancelled"]


def create_app(config: DevBrainConfig | None = None) -> FastAPI:
    config = config or DevBrainConfig.from_env()
    signer = ensure_keys(config.key_dir)
    seed = load_seed(config.seed_file or SEED_FILE)
    store = Store(config.db_path or config.key_dir / "devbrain.sqlite3")
    services = DevBrainServices(seed, store)
    sessions = Sessions(store, seed, config)
    proxy_settings = DataProxySettings(engine_url=config.engine_url)
    client = httpx.AsyncClient(transport=config.engine_transport) if config.engine_transport else httpx.AsyncClient()
    if not config.service_token:
        log.warning("devbrain_no_service_token: the integration API refuses every call until BRAIN_SERVICE_TOKEN is set")

    async def deliver(event: dict) -> None:
        # The same checks as POST /notifications: a malformed event or one with a figure is not delivered (and so
        # not acknowledged), and is left in the engine's outbox to be looked at.
        request = NotificationRequest.model_validate(event)
        if has_figure(request.text):
            raise Invalid("A notification carries no figure.", code="figure_in_title")
        await services.deliver(request)

    poller = OutboxPoller(deliver=deliver, signer=signer, settings=proxy_settings, client=client,
                          interval_seconds=config.poll_interval_seconds)

    @contextlib.asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        stop = asyncio.Event()
        task = asyncio.create_task(poller.run(stop)) if config.poll_outbox else None
        try:
            yield
        finally:
            stop.set()
            if task is not None:
                await task
            await client.aclose()
            store.close()

    app = FastAPI(title="devbrain", description="Stands in for Brain in development and CI. Not Brain.",
                  lifespan=lifespan)
    app.state.signer, app.state.seed, app.state.store = signer, seed, store
    app.state.services, app.state.poller, app.state.client = services, poller, client

    auth_router, current_user = build_auth(sessions)
    app.include_router(auth_router)
    app.include_router(build_data_proxy_router(
        current_user=current_user,
        claims_for=lambda person: person.claims() if person.active else None,
        signer=signer, settings=proxy_settings, client=client, prefix="/brain/data",
    ))
    app.include_router(build_integration_router(services=services, service_token=config.service_token))

    @app.get("/health", summary="Liveness", response_description="ok")
    async def health() -> dict:
        return {"status": "ok", "service": "devbrain", "engine_url": config.engine_url, "key_id": signer.kid}

    Me = Annotated[SeedPerson, Depends(current_user)]

    @app.get("/brain/dev/tasks", summary="My tasks (development)", response_description="Tasks")
    async def my_tasks(person: Me) -> dict:
        return {"items": [t.model_dump(mode="json") for t in services.tasks_for(person.id)]}

    @app.post("/brain/dev/tasks/{task_id}/status", summary="Change a task's status (development)",
              response_description="The task")
    async def set_status(task_id: str, body: StatusRequest, person: Me) -> dict:
        try:
            return services.set_status(person.id, task_id, body.status).model_dump(mode="json")
        except IntegrationError as error:
            raise HTTPException(error.status, {"code": error.code, "message": error.message}) from error

    @app.get("/brain/dev/notifications", summary="My notification log (development)",
             response_description="What Brain would have delivered to me")
    async def my_notifications(person: Me) -> dict:
        return {"items": store.notifications_for(person.id)}

    @app.get("/brain/dev/mappings", summary="Brain ids to data names (development)",
             response_description="Companies to businesses, projects to project codes")
    async def mappings() -> dict:
        return seed.mappings()

    return app


def __getattr__(name: str):
    # `devbrain.main:app` builds the app from the environment on first use, so importing the module (tests) does not.
    if name == "app":
        built = create_app()
        globals()["app"] = built
        return built
    raise AttributeError(name)
