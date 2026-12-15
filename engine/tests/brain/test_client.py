"""The Brain client's own behaviour: retries only where safe, errors kept, figures refused before Brain is asked."""

from __future__ import annotations

from datetime import date

import httpx
import pytest

from app.brain import (
    BrainClient,
    BrainInvalid,
    BrainNotFound,
    BrainSettings,
    BrainUnavailable,
    TaskRequest,
    is_devbrain,
)

TASK = TaskRequest(link_id="lnk-1", project_id="prj-trt", owner_id="layla", due_date=date(2027, 1, 15),
                   title="Bring collections back to plan")
TASK_JSON = {"id": "t1", "project_id": "prj-trt", "title": "x", "status": "open", "url": "/projects/prj-trt/tasks/t1"}


class Brain(httpx.BaseTransport):
    """Answers from a list, in order; an exception in the list is raised instead."""

    def __init__(self, *answers) -> None:
        self.answers = list(answers)
        self.requests: list[httpx.Request] = []

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise type(answer)(str(answer), request=request)
        return answer


def client(transport: Brain, retries: int = 2) -> BrainClient:
    settings = BrainSettings(_env_file=None, integration_url="http://brain/internal/data/v1",
                             service_token="svc", retries=retries)
    return BrainClient(settings, transport=transport, sleep=lambda s: None)


def test_an_unconfigured_client_is_unavailable_and_sends_nothing():
    with pytest.raises(BrainUnavailable):
        BrainClient(BrainSettings(_env_file=None, integration_url="", service_token="")).org()


def test_the_service_credential_and_the_base_path_are_used():
    brain = Brain(httpx.Response(200, json={"contract": "1", "service": "brain"}))
    client(brain).meta()
    assert brain.requests[0].headers["authorization"] == "Bearer svc"
    assert str(brain.requests[0].url) == "http://brain/internal/data/v1/meta"


def test_a_read_is_retried_on_a_transport_error_and_on_a_503():
    brain = Brain(httpx.ConnectError("down"), httpx.Response(503), httpx.Response(200, json={"contract": "1"}))
    assert client(brain).meta().contract == "1"
    assert len(brain.requests) == 3


def test_raising_a_task_is_retried_with_the_same_idempotency_key():
    brain = Brain(httpx.ReadTimeout("slow"), httpx.Response(201, json=TASK_JSON))
    task = client(brain).create_task("hana", TASK, "lnk-1")
    assert task.id == "t1" and len(brain.requests) == 2
    assert {r.headers["idempotency-key"] for r in brain.requests} == {"lnk-1"}
    assert brain.requests[0].headers["x-acting-person"] == "hana"


def test_raising_a_task_needs_a_key():
    with pytest.raises(ValueError):
        client(Brain()).create_task("hana", TASK, "")


def test_after_the_retries_brain_is_unavailable():
    brain = Brain(*[httpx.ConnectError("down")] * 3)
    with pytest.raises(BrainUnavailable):
        client(brain).org()
    assert len(brain.requests) == 3


def test_a_refusal_is_not_retried_and_keeps_brains_code():
    brain = Brain(httpx.Response(404, json={"detail": {"code": "not_found", "message": "No such task."}}))
    with pytest.raises(BrainNotFound) as raised:
        client(brain).add_watcher("karim", "nope", "karim")
    assert raised.value.code == "not_found" and len(brain.requests) == 1


def test_a_figure_is_refused_before_brain_is_asked():
    brain = Brain()
    with pytest.raises(BrainInvalid) as raised:
        client(brain).create_task("hana", TaskRequest(**{**TASK.__dict__, "title": "Collect AED 1.2M"}), "k")
    assert raised.value.code == "figure_in_title"
    with pytest.raises(BrainInvalid):
        client(brain).notify({"id": "e", "text": "Collections at 78%"})
    assert brain.requests == []


def test_tasks_follow_brains_pages_and_split_long_id_lists():
    page1 = {"items": [{**TASK_JSON, "id": "t1"}], "next": "1"}
    page2 = {"items": [{**TASK_JSON, "id": "t2"}], "next": None}
    rest = {"items": [{**TASK_JSON, "id": "t3"}], "next": None}
    brain = Brain(httpx.Response(200, json=page1), httpx.Response(200, json=page2), httpx.Response(200, json=rest))
    ids = [f"id{n}" for n in range(250)]
    tasks = client(brain).tasks(ids=ids)
    assert [t.id for t in tasks] == ["t1", "t2", "t3"]
    assert brain.requests[1].url.params["cursor"] == "1"
    assert len(brain.requests[0].url.params["ids"].split(",")) == 200
    assert len(brain.requests[2].url.params["ids"].split(",")) == 50


def test_devbrain_is_recognised_for_the_production_guard():
    assert is_devbrain("http://devbrain:8021/internal/data/v1")
    assert is_devbrain("http://127.0.0.1:8021/internal/data/v1")
    assert not is_devbrain("http://backend.apps.svc:8012/internal/data/v1")
