"""Brain's integration API for the data engine. Contract: `docs/contracts/brain-integration.md`.

Routes (prefix `/internal/data/v1`); every one needs `Authorization: Bearer <BRAIN_SERVICE_TOKEN>`, the data engine's
credential, compared in constant time. Routes marked "as the person" also need `X-Acting-Person: <account id>`, a
known and active person; Brain then acts with that person's own rights.

    GET  /meta                              contract version
    GET  /people?ids=                       people by id (at most 200)
    GET  /people/search?q=&limit=           people by name or title
    GET  /people/{person_id}/positions      roles and permissions (for jobs that run later as the person)
    GET  /org                               companies, departments, projects with work areas
    GET  /projects/{project_id}/members     as the person: members and their open work, for owner suggestions
    POST /tasks                             as the person: raise a task. Idempotency-Key required. 201, or 200 on replay
    GET  /tasks?ids=&link_ids=&cursor=&limit=   task state, deleted tasks included
    POST /tasks/{task_id}/facts             a fact from the engine; Brain derives the state. Repeat fact ids ignored
    POST /tasks/{task_id}/watchers          as the person: watch a task
    POST /notifications                     deliver an outbox event. Repeat event ids ignored. 202
    POST /context/search                    as the person: meetings, mail, WhatsApp, tasks, documents about a figure
    GET  /meetings/series?project_id=       as the person: meeting series, for rooms on a series
    GET  /meetings/{meeting_id}/statements  as the person: what was said, for claims from meetings

Errors: `{"detail": {"code": "...", "message": "..."}}` - Brain's HTTPException shape - with the codes
`unauthenticated` (401), `forbidden` (403), `not_found` (404), `idempotency_mismatch` / `conflict` (409),
`invalid` and `figure_in_title` (422).
"""

# No `from __future__ import annotations` here: the routes' dependencies are made inside the factory, and FastAPI
# must see their annotations as objects, not strings it cannot resolve outside the factory.

import hmac
from collections.abc import Callable
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, Response, status

from .errors import IntegrationError
from .guard import has_figure
from .protocol import BrainServices
from .schemas import (
    ContextSearchOut,
    ContextSearchRequest,
    FactOut,
    FactRequest,
    MeetingStatementsOut,
    MembersOut,
    MetaOut,
    NotificationOut,
    NotificationRequest,
    OrgOut,
    PeopleOut,
    PositionsOut,
    SeriesListOut,
    TaskCreateRequest,
    TaskOut,
    TaskPageOut,
    WatcherRequest,
)

MAX_IDS = 200


def _fail(status_code: int, code: str, message: str) -> HTTPException:
    return HTTPException(status_code=status_code, detail={"code": code, "message": message})


def _mapped(error: IntegrationError) -> HTTPException:
    return _fail(error.status, error.code, error.message)


def _ids(values: list[str] | None) -> list[str]:
    out: list[str] = []
    for value in values or []:
        out.extend(v.strip() for v in value.split(",") if v.strip())
    if len(out) > MAX_IDS:
        raise _fail(422, "invalid", f"At most {MAX_IDS} ids at once.")
    return list(dict.fromkeys(out))


def build_integration_router(
    *,
    services: BrainServices | Callable[[Request], BrainServices],
    service_token: str | Callable[[Request], str],
    prefix: str = "/internal/data/v1",
) -> APIRouter:
    """The router, over Brain's services. `services` and `service_token` are values or functions of the request
    (to read them from `app.state` / settings). An empty token refuses every call."""

    def get_services(request: Request) -> BrainServices:
        return services(request) if callable(services) and not isinstance(services, BrainServices) else services

    def engine_caller(request: Request, authorization: Annotated[str | None, Header()] = None) -> str:
        expected = service_token(request) if callable(service_token) else service_token
        given = (authorization or "").removeprefix("Bearer ").strip()
        if not expected or not given or not hmac.compare_digest(given.encode(), expected.encode()):
            raise _fail(401, "unauthenticated", "The data engine's service credential is missing or wrong.")
        return "data-engine"

    async def acting_person(
        request: Request,
        x_acting_person: Annotated[str | None, Header(description="The person Brain acts as")] = None,
    ) -> str:
        if not x_acting_person:
            raise _fail(422, "invalid", "X-Acting-Person names the person this is done as.")
        found = await get_services(request).positions(x_acting_person)
        if found is None or not found.active:
            raise _fail(403, "forbidden", "That person has no access to Brain.")
        return x_acting_person

    router = APIRouter(prefix=prefix, tags=["data-integration"], dependencies=[Depends(engine_caller)])
    Svc = Annotated[BrainServices, Depends(get_services)]
    Acting = Annotated[str, Depends(acting_person)]

    @router.get("/meta", summary="Contract version", response_description="The version this Brain serves",
                description="The integration contract version. The engine tolerates one version either way.")
    async def meta(svc: Svc) -> MetaOut:
        return MetaOut(service=svc.name)

    @router.get("/people", summary="People by id", response_description="The people that exist",
                description="People by task-engine account id: `?ids=a,b` or `?ids=a&ids=b`, at most 200. Unknown "
                            "ids are left out. Names, titles and initials only; never a contact detail.")
    async def people(svc: Svc, ids: Annotated[list[str] | None, Query()] = None) -> PeopleOut:
        return PeopleOut(items=await svc.people(_ids(ids)))

    @router.get("/people/search", summary="Search people", response_description="Matches, best first",
                description="People whose name or title matches `q`. Hidden people are never returned.")
    async def search_people(svc: Svc, q: Annotated[str, Query(min_length=1, max_length=100)],
                            limit: Annotated[int, Query(ge=1, le=50)] = 20) -> PeopleOut:
        return PeopleOut(items=await svc.search_people(q, limit))

    @router.get("/people/{person_id}/positions", summary="A person's positions",
                response_description="Roles, where they are held, and permission strings",
                description="What a person token would carry for this person now: for a job that runs later as "
                            "them. 404 for nobody Brain knows; `active: false` for somebody who may not sign in.")
    async def positions(person_id: str, svc: Svc) -> PositionsOut:
        found = await svc.positions(person_id)
        if found is None:
            raise _fail(404, "not_found", "No such person.")
        return found

    @router.get("/org", summary="The organisation", response_description="Companies, departments and projects",
                description="Companies, departments and projects with their ids, a project's company, department, "
                            "lead and work areas (the parent tasks a task can be filed under).")
    async def org(svc: Svc) -> OrgOut:
        return await svc.org()

    @router.get("/projects/{project_id}/members", summary="A project's members, as the person",
                response_description="Members with their open work on the project",
                description="For Raise task's owner suggestion. 403 when the person cannot see the project.")
    async def members(project_id: str, svc: Svc, acting: Acting) -> MembersOut:
        try:
            return MembersOut(items=await svc.project_members(acting, project_id))
        except IntegrationError as error:
            raise _mapped(error) from error

    @router.post("/tasks", summary="Raise a task, as the person", response_description="The task",
                 status_code=201, description="Creates the task in the task engine as the person, carrying the "
                 "engine's link id. `Idempotency-Key` is required: a replay answers 200 with the same task; the "
                 "same key with another body is 409 `idempotency_mismatch`. A figure in the title or description "
                 "is 422 `figure_in_title`.")
    async def create_task(body: TaskCreateRequest, response: Response, svc: Svc, acting: Acting,
                          idempotency_key: Annotated[str | None, Header()] = None) -> TaskOut:
        if not idempotency_key:
            raise _fail(422, "invalid", "Idempotency-Key is required to raise a task.")
        if has_figure(body.title) or has_figure(body.description):
            raise _fail(422, "figure_in_title", "A task carries names and directions only, never a figure.")
        try:
            task, created = await svc.create_task(acting, body, idempotency_key)
        except IntegrationError as error:
            raise _mapped(error) from error
        if not created:
            response.status_code = status.HTTP_200_OK
        return task

    @router.get("/tasks", summary="Task state", response_description="A page of tasks",
                description="Tasks by `ids` and/or `link_ids` (each at most 200), deleted ones included with "
                            "`deleted: true`. Paged with `cursor` and `limit`.")
    async def tasks(svc: Svc, ids: Annotated[list[str] | None, Query()] = None,
                    link_ids: Annotated[list[str] | None, Query()] = None,
                    cursor: str | None = None, limit: Annotated[int, Query(ge=1, le=200)] = 100) -> TaskPageOut:
        wanted, links = _ids(ids), _ids(link_ids)
        if not wanted and not links:
            raise _fail(422, "invalid", "Name tasks by ids or link_ids.")
        return await svc.tasks(wanted, links, cursor, limit)

    @router.post("/tasks/{task_id}/facts", summary="Tell Brain a fact", response_description="The derived state",
                 description="A fact the engine found on a load: `target_met`, `not_met` or `under_review`. Brain "
                             "derives the task's state. A repeated `fact_id` changes nothing (`applied: false`).")
    async def add_fact(task_id: str, body: FactRequest, svc: Svc) -> FactOut:
        try:
            return await svc.add_fact(task_id, body)
        except IntegrationError as error:
            raise _mapped(error) from error

    @router.post("/tasks/{task_id}/watchers", summary="Watch a task, as the person", response_description="The task",
                 description="Adds a watcher, as the person (Raise task's Watch). Adding a watcher twice is harmless.")
    async def add_watcher(task_id: str, body: WatcherRequest, svc: Svc, acting: Acting) -> TaskOut:
        try:
            return await svc.add_watcher(acting, task_id, body.person_id)
        except IntegrationError as error:
            raise _mapped(error) from error

    @router.post("/notifications", summary="Deliver a notification", response_description="Accepted",
                 status_code=202, description="Delivers an outbox event through Brain's notifications. The text "
                 "carries no figure (422 `figure_in_title`). A repeated event id is accepted and ignored.")
    async def deliver(body: NotificationRequest, svc: Svc) -> NotificationOut:
        if has_figure(body.text):
            raise _fail(422, "figure_in_title", "A notification carries names and directions only, never a figure.")
        try:
            return await svc.deliver(body)
        except IntegrationError as error:
            raise _mapped(error) from error

    @router.post("/context/search", summary="Context around a figure, as the person",
                 response_description="What the person may open, and a count of what they may not",
                 description="Meetings, mail, WhatsApp, tasks and documents about the projects, counterparty and "
                             "period, by the rule that decides whether the person may open each. Items they may not "
                             "open are only counted.")
    async def context_search(body: ContextSearchRequest, svc: Svc, acting: Acting) -> ContextSearchOut:
        try:
            return await svc.context_search(acting, body)
        except IntegrationError as error:
            raise _mapped(error) from error

    @router.get("/meetings/series", summary="Meeting series, as the person", response_description="Series",
                description="Meeting series the person can see, optionally of one project.")
    async def meeting_series(svc: Svc, acting: Acting, project_id: str | None = None) -> SeriesListOut:
        try:
            return SeriesListOut(items=await svc.meeting_series(acting, project_id))
        except IntegrationError as error:
            raise _mapped(error) from error

    @router.get("/meetings/{meeting_id}/statements", summary="What was said, as the person",
                response_description="The meeting and its statements",
                description="Statements of one meeting, for claims from meetings. 403 when the person may not open it.")
    async def meeting_statements(meeting_id: str, svc: Svc, acting: Acting) -> MeetingStatementsOut:
        try:
            return await svc.meeting_statements(acting, meeting_id)
        except IntegrationError as error:
            raise _mapped(error) from error

    return router


__all__: list[Any] = ["build_integration_router"]
