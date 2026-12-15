"""A module's own background job runs through the real queue, as the person who asked."""

import pytest

from app import jobs, worker
from app.errors import ServiceError
from app.platform import job_kinds
from app.platform.actor import current_actor


class NoModel:
    calls = 0
    usage: dict = {}


@pytest.fixture(autouse=True)
def empty(monkeypatch):
    monkeypatch.setattr(job_kinds, "_kinds", {})


def run_one():
    worker.handle(jobs.claim(), model=NoModel())


def test_a_modules_job_runs_as_the_person_who_queued_it_and_saves_once(client, loads):
    saved = []

    def run(payload, pub, job, model, emit):
        return {"status": "succeeded", "who": current_actor().id, "said": payload["say"]}

    def persist(conn, job, result):
        saved.append(result["said"])
        return dict(result, saved=True)

    job_kinds.register_job("t_job", run, persist)
    me = current_actor().id
    queued = jobs.submit("t_job", {"say": "hello"}, "key-1")
    assert jobs.submit("t_job", {"say": "hello"}, "key-1")["job_id"] == queued["job_id"]
    run_one()
    row = jobs.get_job(queued["job_id"])
    assert row["status"] == "succeeded" and saved == ["hello"]
    assert row["result"]["who"] == me and row["result"]["saved"] is True


def test_a_modules_job_that_fails_saves_nothing(client, loads):
    saved = []

    def run(payload, pub, job, model, emit):
        raise ServiceError("out_of_scope", "No.", 403)

    job_kinds.register_job("t_job", run, lambda conn, job, result: saved.append(1))
    queued = jobs.submit("t_job", {}, "key-2")
    run_one()
    row = jobs.get_job(queued["job_id"])
    assert row["status"] == "failed" and row["error"]["code"] == "out_of_scope" and saved == []


def test_an_engine_kind_cannot_be_taken():
    with pytest.raises(ValueError):
        job_kinds.register_job("export", lambda *a: {})
