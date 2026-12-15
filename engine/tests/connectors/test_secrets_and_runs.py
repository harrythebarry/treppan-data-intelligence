"""No secret in a response, a log line or an error; scheduled syncs run as the schedule; a
published load is audited."""

import logging

import pytest
from cryptography.fernet import Fernet
from pydantic import SecretStr
from sqlalchemy import text

from app import connectors
from app.jobs import claim, get_job
from app.worker import handle
from tests.conftest import as_persona
from tests.fakes import FakeModels

P = "/api/v1/integrations"
ADMIN = as_persona("data_admin")
PASSWORD = "Pw-only-for-tests-7731"


@pytest.fixture(autouse=True)
def portal(monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings(), "integration_secret_key",
                        SecretStr(Fernet.generate_key().decode()))
    monkeypatch.setattr(settings(), "connector_root", None)


def create(client, **body):
    response = client.post(P + "/connections", json=body, headers=ADMIN)
    assert response.status_code == 201, response.text
    return response.json()


def test_scrub_takes_out_every_secret_and_key_line():
    key = "-----BEGIN KEY-----\nabcdefgh1234\n-----END KEY-----"
    out = connectors.scrub(f"bad {PASSWORD} and abcdefgh1234 too", {"p": PASSWORD, "k": key})
    assert PASSWORD not in out and "abcdefgh1234" not in out


def test_a_failed_sync_names_no_secret_in_the_job_the_run_or_the_log(
        client, database, monkeypatch, caplog):
    class Boom(Exception):
        pass

    def broken(values, secrets):
        raise ConnectionError(f"login failed with {secrets['password']}")

    monkeypatch.setattr(connectors, "sftp_client", broken)
    made = create(client, name="Leaky SFTP", connector="sftp_extracts",
                  settings={"host": "h.example.ae", "username": "u", "remote_path": "/out"},
                  secrets={"password": PASSWORD})
    assert client.post(f"{P}/connections/{made['id']}/sync", headers=ADMIN).status_code == 202
    with caplog.at_level(logging.DEBUG):
        handle(claim(), FakeModels())
    detail = client.get(f"{P}/connections/{made['id']}", headers=ADMIN)
    from app.db import engine

    with engine("admin").connect() as conn:
        jobs = conn.execute(text("SELECT error,result FROM ops.jobs")).all()
    everything = detail.text + str(jobs) + caplog.text
    assert PASSWORD not in everything
    assert detail.json()["runs"][0]["status"] == "failed"
    listing = client.get(P + "/connections", headers=ADMIN).text
    assert PASSWORD not in listing and PASSWORD not in client.get(
        P + "/connectors", headers=ADMIN).text


def test_a_refused_folder_stops_the_sync_job(client, monkeypatch, tmp_path):
    from app.config import settings

    root = tmp_path / "mount"
    root.mkdir()
    monkeypatch.setattr(settings(), "connector_root", root)
    made = create(client, name="Outside", connector="extract_folder",
                  settings={"path": str(tmp_path)})
    assert client.post(f"{P}/connections/{made['id']}/sync", headers=ADMIN).status_code == 202
    job = claim()
    handle(job, FakeModels())
    row = get_job(job["id"])
    assert row["status"] != "succeeded" and "not inside" in str(row["error"])


def test_a_scheduled_sync_runs_as_the_schedule_and_a_published_load_is_audited(
        client, database, monkeypatch):
    from app.db import engine, publication

    made = create(client, name="Nightly", connector="extract_folder",
                  settings={"path": str(database["input_dir"])}, schedule="daily")
    with engine("admin").begin() as conn:
        conn.execute(text("UPDATE ops.connections SET next_run_at=now()-interval '1 minute'"))
    connectors.queue_due()
    with engine("admin").connect() as conn:
        user = conn.execute(text("SELECT user_id FROM ops.jobs WHERE kind='connection_sync'")
                            ).scalar_one()
    assert user == "system:schedule"

    active = str(publication()["id"])
    import app.ingestion as ingestion
    import app.semantics as semantics

    monkeypatch.setattr(ingestion, "import_load",
                        lambda folder: {"imported": True, "id": "b1", "as_of": "2026-12-01",
                                        "label": "December"})
    monkeypatch.setattr(semantics, "publish_context", lambda batch: {"publication_id": active})
    job = claim()
    handle(job, FakeModels())
    assert get_job(job["id"])["status"] == "succeeded"
    with engine("admin").connect() as conn:
        rows = conn.execute(text("SELECT actor,after FROM di.audit WHERE action='load.published'")
                            ).mappings().all()
    assert rows and rows[0]["actor"] == "system:schedule" and rows[0]["after"]["active"] is True
    assert made["id"]
