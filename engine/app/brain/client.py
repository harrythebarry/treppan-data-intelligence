"""The engine's one way to reach Brain: its integration API (ARCHITECTURE sections 6 and 7).

    from app.brain import brain
    brain().create_task("rania", TaskRequest(...), idempotency_key=link_id)

One long-lived `httpx.Client`, `Authorization: Bearer <BRAIN_SERVICE_TOKEN>`. Every call this client makes is safe
to repeat, so each is retried on a transport error or a 502/503/504: reads by nature; raising a task carries an
`Idempotency-Key`; a fact and a notification carry stable ids Brain de-duplicates (and send them as the key too);
adding a watcher twice changes nothing. A 4xx is never retried.

"As the person" calls name the person in `X-Acting-Person`; Brain then acts with that person's own rights.
Text that leaves the engine (a task title or description, a notification) is refused here when it holds a figure,
before Brain is asked, with `BrainInvalid("figure_in_title")`.

Tests and other modules use `app.brain.stub.StubBrain` through `use_brain(...)`; nothing here needs a network.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any, Protocol, runtime_checkable

import httpx

from .errors import BrainInvalid, BrainUnavailable, error_for
from .schemas import (
    ContextQuery,
    ContextResult,
    Delivery,
    Fact,
    FactResult,
    MeetingSeries,
    MeetingStatements,
    Member,
    Meta,
    Org,
    Person,
    Positions,
    Task,
    TaskRequest,
    has_figure,
)
from .settings import BrainSettings

log = logging.getLogger(__name__)

CONTRACT_VERSION = "1"
RETRY_STATUSES = frozenset({502, 503, 504})
MAX_IDS = 200


@runtime_checkable
class BrainPort(Protocol):
    """What the engine may ask of Brain. `BrainClient` and `StubBrain` both implement it."""

    def meta(self) -> Meta: ...
    def people(self, ids: list[str] | tuple[str, ...]) -> list[Person]: ...
    def search_people(self, query: str, limit: int = 20) -> list[Person]: ...
    def positions(self, person_id: str) -> Positions | None: ...
    def org(self) -> Org: ...
    def project_members(self, acting: str, project_id: str) -> list[Member]: ...
    def create_task(self, acting: str, request: TaskRequest, idempotency_key: str) -> Task: ...
    def tasks(self, ids: tuple[str, ...] | list[str] = (), link_ids: tuple[str, ...] | list[str] = ()) -> list[Task]: ...
    def add_fact(self, task_id: str, fact: Fact) -> FactResult: ...
    def add_watcher(self, acting: str, task_id: str, person_id: str) -> Task: ...
    def notify(self, event: dict[str, Any]) -> Delivery: ...
    def context_search(self, acting: str, query: ContextQuery) -> ContextResult: ...
    def meeting_series(self, acting: str, project_id: str | None = None) -> list[MeetingSeries]: ...
    def meeting_statements(self, acting: str, meeting_id: str) -> MeetingStatements: ...


def _check_words(*texts: str | None) -> None:
    if any(has_figure(t) for t in texts):
        raise BrainInvalid(422, "figure_in_title", "Text sent to Brain carries names and directions only.")


def _chunks(values: list[str] | tuple[str, ...]) -> Iterator[list[str]]:
    unique = list(dict.fromkeys(values))
    for start in range(0, len(unique), MAX_IDS):
        yield unique[start:start + MAX_IDS]


class BrainClient:
    def __init__(self, settings: BrainSettings | None = None, *,
                 transport: httpx.BaseTransport | None = None, sleep=time.sleep) -> None:
        self.settings = settings or BrainSettings()
        self._sleep = sleep
        self._http = httpx.Client(
            base_url=self.settings.integration_url.rstrip("/"),
            transport=transport,
            timeout=httpx.Timeout(self.settings.read_timeout_seconds,
                                  connect=self.settings.connect_timeout_seconds),
            headers={"Accept": "application/json"},
        )

    def close(self) -> None:
        self._http.close()

    # ------------------------------------------------------------------ the one request path
    def _request(self, method: str, path: str, *, acting: str | None = None, key: str | None = None,
                 params: Any = None, json: Any = None, not_found_ok: bool = False) -> Any:
        if not self.settings.configured:
            raise BrainUnavailable("BRAIN_INTEGRATION_URL and BRAIN_SERVICE_TOKEN are not set")
        headers = {"Authorization": f"Bearer {self.settings.service_token.get_secret_value()}"}
        if acting:
            headers["X-Acting-Person"] = acting
        if key:
            headers["Idempotency-Key"] = key
        attempts = 1 + self.settings.retries
        last: Exception | str = ""
        for attempt in range(1, attempts + 1):
            try:
                response = self._http.request(method, path, params=params, json=json, headers=headers)
            except httpx.TransportError as error:
                last = error
                log.warning("brain_unreachable", extra={"path": path, "attempt": attempt,
                                                        "error": type(error).__name__})
            else:
                if response.status_code in RETRY_STATUSES:
                    last = f"status {response.status_code}"
                    log.warning("brain_unavailable", extra={"path": path, "attempt": attempt,
                                                            "status": response.status_code})
                elif response.status_code == 404 and not_found_ok:
                    return None
                elif response.status_code >= 400:
                    raise self._error(response)
                else:
                    return response.json() if response.content else None
            if attempt < attempts:
                self._sleep(self.settings.backoff_seconds * (2 ** (attempt - 1)))
        raise BrainUnavailable(f"Brain did not answer {method} {path}: {last}")

    @staticmethod
    def _error(response: httpx.Response):
        try:
            detail = response.json().get("detail")
        except ValueError:
            detail = None
        if isinstance(detail, dict):
            return error_for(response.status_code, str(detail.get("code") or "error"), str(detail.get("message") or ""))
        default = {401: "unauthenticated", 403: "forbidden", 404: "not_found", 409: "conflict"}
        return error_for(response.status_code, default.get(response.status_code, "invalid"),
                         detail if isinstance(detail, str) else "")

    # ------------------------------------------------------------------ people and the organisation
    def meta(self) -> Meta:
        return Meta.from_json(self._request("GET", "/meta"))

    def people(self, ids):
        out: list[Person] = []
        for chunk in _chunks(ids):
            body = self._request("GET", "/people", params={"ids": ",".join(chunk)})
            out += [Person.from_json(p) for p in body["items"]]
        return out

    def search_people(self, query: str, limit: int = 20) -> list[Person]:
        body = self._request("GET", "/people/search", params={"q": query, "limit": limit})
        return [Person.from_json(p) for p in body["items"]]

    def positions(self, person_id: str) -> Positions | None:
        body = self._request("GET", f"/people/{person_id}/positions", not_found_ok=True)
        return None if body is None else Positions.from_json(body)

    def org(self) -> Org:
        return Org.from_json(self._request("GET", "/org"))

    def project_members(self, acting: str, project_id: str) -> list[Member]:
        body = self._request("GET", f"/projects/{project_id}/members", acting=acting)
        return [Member.from_json(m) for m in body["items"]]

    # ------------------------------------------------------------------ tasks
    def create_task(self, acting: str, request: TaskRequest, idempotency_key: str) -> Task:
        if not idempotency_key:
            raise ValueError("raising a task needs an idempotency key (use the link id)")
        _check_words(request.title, request.description)
        return Task.from_json(self._request("POST", "/tasks", acting=acting, key=idempotency_key,
                                            json=request.to_json()))

    def tasks(self, ids=(), link_ids=()) -> list[Task]:
        """Every task named, following Brain's pages. Deleted tasks come back with `deleted=True`."""
        out: list[Task] = []
        for field_name, values in (("ids", ids), ("link_ids", link_ids)):
            for chunk in _chunks(values):
                cursor: str | None = None
                while True:
                    params = {field_name: ",".join(chunk), "limit": MAX_IDS}
                    if cursor:
                        params["cursor"] = cursor
                    body = self._request("GET", "/tasks", params=params)
                    out += [Task.from_json(t) for t in body["items"]]
                    cursor = body.get("next")
                    if not cursor:
                        break
        seen: dict[str, Task] = {}
        for task in out:
            seen.setdefault(task.id, task)
        return list(seen.values())

    def add_fact(self, task_id: str, fact: Fact) -> FactResult:
        return FactResult.from_json(self._request("POST", f"/tasks/{task_id}/facts", key=fact.fact_id,
                                                  json=fact.to_json()))

    def add_watcher(self, acting: str, task_id: str, person_id: str) -> Task:
        return Task.from_json(self._request("POST", f"/tasks/{task_id}/watchers", acting=acting,
                                            key=f"watch:{task_id}:{person_id}", json={"person_id": person_id}))

    # ------------------------------------------------------------------ notifications, context, meetings
    def notify(self, event: dict[str, Any]) -> Delivery:
        """Deliver an outbox-shaped event directly (the outbox poller is the usual path)."""
        _check_words(event.get("text"))
        return Delivery.from_json(self._request("POST", "/notifications", key=str(event.get("id") or ""), json=event))

    def context_search(self, acting: str, query: ContextQuery) -> ContextResult:
        return ContextResult.from_json(self._request("POST", "/context/search", acting=acting, json=query.to_json()))

    def meeting_series(self, acting: str, project_id: str | None = None) -> list[MeetingSeries]:
        params = {"project_id": project_id} if project_id else None
        body = self._request("GET", "/meetings/series", acting=acting, params=params)
        return [MeetingSeries(s["id"], s["name"], s.get("project_id")) for s in body["items"]]

    def meeting_statements(self, acting: str, meeting_id: str) -> MeetingStatements:
        return MeetingStatements.from_json(self._request("GET", f"/meetings/{meeting_id}/statements", acting=acting))


# ---------------------------------------------------------------------- the process's client
_current: BrainPort | None = None


def brain() -> BrainPort:
    """The client for this process, built from `BrainSettings` on first use."""
    global _current
    if _current is None:
        _current = BrainClient()
    return _current


def set_brain(port: BrainPort | None) -> BrainPort | None:
    """Replace the process's client (None: rebuild from settings on next use). Returns the previous one."""
    global _current
    previous, _current = _current, port
    return previous


@contextmanager
def use_brain(port: BrainPort) -> Iterator[BrainPort]:
    """For tests: `with use_brain(StubBrain(...)) as stub: ...`."""
    previous = set_brain(port)
    try:
        yield port
    finally:
        set_brain(previous)
