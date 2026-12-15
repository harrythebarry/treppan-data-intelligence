"""The data-integration portal: who may use it, secrets, tests, syncs and schedules."""

import json
from datetime import datetime, timezone

import pytest
from cryptography.fernet import Fernet
from pydantic import SecretStr
from sqlalchemy import text

from app.jobs import claim, get_job
from app.worker import handle
from tests.conftest import as_persona
from tests.fakes import FakeModels

P = "/api/v1/integrations"
ADMIN = as_persona("data_admin")


@pytest.fixture(autouse=True)
def secret_key(monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings(), "integration_secret_key",
                        SecretStr(Fernet.generate_key().decode()))


def create(client, **body):
    response = client.post(P + "/connections", json=body, headers=ADMIN)
    assert response.status_code == 201, response.text
    return response.json()


def test_only_the_data_administrator_gets_in(client):
    assert client.get(P + "/connections").status_code == 403  # the CFO by default
    assert client.get(P + "/connections", headers=as_persona("finance_manager")).status_code == 403
    catalogue = client.get(P + "/connectors", headers=ADMIN).json()
    ids = {c["id"] for c in catalogue["connectors"]}
    assert {"extract_folder", "sftp_extracts", "bank_sftp", "oracle_fusion", "oracle_ebs",
            "sap_s4hana", "dynamics_365", "yardi", "salesforce", "opera", "relational_db",
            "rest_api"} == ids
    assert {d["name"] for d in catalogue["contract"]} >= {"gl_entries", "bank_transactions"}
    assert catalogue["secrets_ready"] is True


def test_an_extract_folder_tests_and_syncs_through_the_pipeline(client, database):
    made = create(client, name="ERP export folder", connector="extract_folder",
                  settings={"path": str(database["input_dir"])})
    assert made["status"] == "new" and made["syncs"] is True
    tested = client.post(f"{P}/connections/{made['id']}/test", headers=ADMIN).json()
    assert tested["status"] == "ok"
    assert tested["summary"] == "3 load folders found, 0 not yet imported."

    accepted = client.post(f"{P}/connections/{made['id']}/sync", headers=ADMIN)
    assert accepted.status_code == 202, accepted.text
    busy = client.post(f"{P}/connections/{made['id']}/sync", headers=ADMIN)
    assert busy.status_code == 409 and busy.json()["error"]["code"] == "sync_running"
    job = claim()
    handle(job, FakeModels())
    result = get_job(job["id"])["result"]
    assert result["summary"] == "0 new loads imported and published; 3 already in the store."
    detail = client.get(f"{P}/connections/{made['id']}", headers=ADMIN).json()
    assert [r["kind"] for r in detail["runs"]] == ["sync", "test"]
    assert detail["status"] == "ok" and detail["last_run_at"] and detail["last_tested_at"]

    missing = create(client, name="Missing folder", connector="extract_folder",
                     settings={"path": "/nowhere/at/all"})
    failed = client.post(f"{P}/connections/{missing['id']}/test", headers=ADMIN).json()
    assert failed["status"] == "failed" and "does not exist" in failed["summary"]


class FakePostgres:
    """`psycopg.connect` as a server that wants one password: what the test proves about secrets
    does not depend on how the machine's own PostgreSQL is set up."""

    def __init__(self, password):
        self.password, self.calls = password, []

    def connect(self, **kwargs):
        import psycopg

        self.calls.append({k: v for k, v in kwargs.items() if k != "password"})
        if kwargs.get("password") != self.password:
            raise psycopg.OperationalError("password authentication failed for user")

        class Session:
            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

            def execute(self, sql):
                class Row:
                    def fetchone(self):
                        return ("17.0",)

                return Row()

        return Session()


def test_secrets_are_encrypted_and_never_returned(client, monkeypatch):
    import psycopg

    from app.config import settings

    password = "Tr3ppan-test-only-9f2c"
    server = FakePostgres(password)
    monkeypatch.setattr(psycopg, "connect", server.connect)
    monkeypatch.setattr(settings(), "connector_allowed_hosts", ["127.0.0.1"])
    base = {"engine": "postgresql", "host": "127.0.0.1", "port": 5432,
            "database": "reporting", "username": "reader"}
    made = create(client, name="Reporting replica", connector="relational_db", settings=base,
                  secrets={"password": password},
                  datasets=[{"dataset": "gl_entries", "source": "finance.gl_lines",
                             "columns": {"entry_id": "line_id", "debit_aed": "dr"}}])
    assert "secrets" not in made and made["secret_fields"] == ["password"]
    assert made["datasets"][0]["columns"] == {"entry_id": "line_id", "debit_aed": "dr"}
    from app.db import engine

    with engine("admin").connect() as conn:
        stored = conn.execute(text("SELECT secrets FROM ops.connections WHERE id=:id"),
                              {"id": made["id"]}).scalar_one()
    assert password.encode() not in bytes(stored)

    signed_in = client.post(f"{P}/connections/{made['id']}/test", headers=ADMIN).json()
    assert signed_in["status"] == "ok" and signed_in["summary"].startswith("Signed in to PostgreSQL")
    client.patch(f"{P}/connections/{made['id']}", json={"secrets": {"password": "wrong"}},
                 headers=ADMIN)
    refused = client.post(f"{P}/connections/{made['id']}/test", headers=ADMIN).json()
    assert refused["status"] == "failed" and "refused" in refused["summary"]
    kept = client.patch(f"{P}/connections/{made['id']}", json={"name": "Reporting replica 2"},
                        headers=ADMIN).json()
    assert kept["secret_fields"] == ["password"]  # an edit without secrets keeps them
    for text_ in (client.get(f"{P}/connections", headers=ADMIN).text,
                  client.get(f"{P}/connections/{made['id']}", headers=ADMIN).text,
                  json.dumps(refused), json.dumps(signed_in)):
        assert password not in text_ and "wrong" not in text_.replace("wrong password", "")

    with monkeypatch.context() as unlisted:
        unlisted.setattr(settings(), "connector_allowed_hosts", [])
        assert "not on the list" in client.post(f"{P}/connections/{made['id']}/test",
                                                headers=ADMIN).json()["summary"]
    erp = create(client, name="Oracle EBS", connector="oracle_ebs",
                 settings={"host": "127.0.0.1", "port": 1, "service_name": "EBSPROD",
                           "username": "apps_ro"}, secrets={"password": "x"})
    unavailable = client.post(f"{P}/connections/{erp['id']}/sync", headers=ADMIN)
    assert unavailable.status_code == 409
    assert unavailable.json()["error"]["code"] == "sync_unavailable"
    unreachable = client.post(f"{P}/connections/{erp['id']}/test", headers=ADMIN).json()
    assert unreachable["status"] == "unreachable"


def test_settings_are_checked(client):
    bad = client.post(P + "/connections", headers=ADMIN, json={
        "name": "No host", "connector": "sftp_extracts", "settings": {"username": "u",
                                                                    "remote_path": "/out"},
        "secrets": {"password": "p"}})
    assert bad.status_code == 422 and bad.json()["error"]["message"] == "Host is required."
    no_secret = client.post(P + "/connections", headers=ADMIN, json={
        "name": "No password", "connector": "sftp_extracts",
        "settings": {"host": "sftp.example.ae", "username": "u", "remote_path": "/out"}})
    assert no_secret.json()["error"]["message"] == "Give a password or a private key."
    leak = client.post(P + "/connections", headers=ADMIN, json={
        "name": "Key in settings", "connector": "rest_api",
        "settings": {"base_url": "https://api.example.ae", "secret": "abc"}})
    assert leak.status_code == 422 and "is a secret" in leak.json()["error"]["message"]
    mapping = client.post(P + "/connections", headers=ADMIN, json={
        "name": "Bad mapping", "connector": "extract_folder", "settings": {"path": "data"},
        "datasets": [{"dataset": "gl_entries", "columns": {"not_a_column": "x"}}]})
    assert mapping.status_code == 422 and "has no column" in mapping.json()["error"]["message"]


def test_a_due_schedule_queues_one_sync(client, database):
    from app.connectors import next_run, queue_due
    from app.db import engine

    made = create(client, name="Nightly drop", connector="extract_folder",
                  settings={"path": str(database["input_dir"])}, schedule="daily",
                  schedule_time="06:00")
    assert made["next_run_at"]
    with engine("admin").begin() as conn:
        conn.execute(text("UPDATE ops.connections SET next_run_at=now()-interval '1 minute' "
                          "WHERE id=:id"), {"id": made["id"]})
    queue_due()
    queue_due()  # the next time was claimed: no second run
    with engine("admin").connect() as conn:
        jobs = conn.execute(text("""SELECT user_id,payload FROM ops.jobs
                                    WHERE kind='connection_sync'""")).mappings().all()
        later = conn.execute(text("SELECT next_run_at FROM ops.connections WHERE id=:id"),
                             {"id": made["id"]}).scalar_one()
    assert len(jobs) == 1 and jobs[0]["user_id"] == "system:schedule"
    assert jobs[0]["payload"]["trigger"] == "schedule"
    assert later > datetime.now(timezone.utc)  # moved on to the next day
    assert next_run("manual", "06:00") is None


class FakeSftp:
    """An SFTP server's view of a local folder: listdir_attr and get, as paramiko gives them."""

    def __init__(self, root):
        self.root = root

    def local(self, path):
        return self.root / path.lstrip("/")

    def listdir_attr(self, path):
        import stat

        import paramiko

        entries = []
        for item in sorted(self.local(path).iterdir()):
            attributes = paramiko.SFTPAttributes()
            attributes.filename = item.name
            attributes.st_mode = (stat.S_IFDIR if item.is_dir() else stat.S_IFREG) | 0o755
            entries.append(attributes)
        return entries

    def get(self, remote, local):
        import shutil

        shutil.copy(self.local(remote), local)

    def close(self):
        pass


def run_sync(client, connection_id):
    assert client.post(f"{P}/connections/{connection_id}/sync", headers=ADMIN).status_code == 202
    job = claim()
    handle(job, FakeModels())
    row = get_job(job["id"])
    assert row["status"] == "succeeded", row["error"]
    return row["result"]


def test_sftp_syncs_collect_loads_and_statements(client, database, monkeypatch, tmp_path):
    from app import connectors
    from app.config import settings

    root = database["input_dir"].parent
    monkeypatch.setattr(connectors, "sftp_client",
                        lambda values, secrets: (FakeSftp(root), FakeSftp(root)))
    sftp = {"host": "sftp.example.ae", "username": "treppan",
            "remote_path": "/" + database["input_dir"].name}
    made = create(client, name="ERP drop over SFTP", connector="sftp_extracts", settings=sftp,
                  secrets={"password": "p"})
    first = run_sync(client, made["id"])
    assert first["summary"] == "3 load folders collected; 0 imported and published."
    landed = settings().input_dir / "erp-drop-over-sftp"
    assert sorted(p.name for p in landed.iterdir()) == sorted(
        p.name for p in database["input_dir"].glob("load_*"))
    again = run_sync(client, made["id"])  # nothing new on the server
    assert again["summary"] == "0 load folders collected; 0 imported and published."

    statements = tmp_path / "outbound"
    statements.mkdir()
    (statements / "20261117.sta").write_text(":20:STMT\n:25:AE070260001234567890123\n")
    (statements / "20261118.sta").write_text(":20:STMT\n")
    monkeypatch.setattr(connectors, "sftp_client",
                        lambda values, secrets: (FakeSftp(tmp_path), FakeSftp(tmp_path)))
    bank = create(client, name="Emirates NBD statements", connector="bank_sftp",
                  settings=dict(sftp, remote_path="/outbound", bank_name="Emirates NBD",
                                statement_format="MT940"), secrets={"password": "p"})
    collected = run_sync(client, bank["id"])
    assert collected["summary"].startswith("2 new statement files collected (2 held).")
    assert run_sync(client, bank["id"])["summary"].startswith("0 new statement files")
    detail = client.get(f"{P}/connections/{bank['id']}", headers=ADMIN).json()
    assert detail["status"] == "attention"  # collected, not yet bank lines


def test_a_secret_sent_in_the_wrong_shape_is_not_echoed(client):
    body = {"name": "x", "connector": "sftp_extracts", "secrets": {"password": 987654321}}
    refused = client.post(P + "/connections", json=body, headers=ADMIN)
    assert refused.status_code == 422 and "987654321" not in refused.text
    assert refused.json()["detail"][0]["loc"][-1] == "password"


def test_a_password_inside_an_address_is_refused_when_saved(client):
    refused = client.post(P + "/connections", headers=ADMIN, json={
        "name": "x", "connector": "rest_api", "settings": {"base_url": "https://u:hunter2hunter2@api.example.ae"}})
    assert refused.status_code == 422 and "user name or password" in refused.text
    assert "hunter2hunter2" not in refused.text


def test_every_change_of_a_connection_is_audited_without_its_secrets(client):
    from app.db import all_rows

    made = create(client, name="Audited", connector="sftp_extracts",
                  settings={"host": "sftp.example.ae", "username": "u", "remote_path": "/out"},
                  secrets={"password": "hunter2hunter2"})
    path = f"{P}/connections/{made['id']}"
    assert client.patch(path, json={"name": "Audited twice", "secrets": {"password": "hunter3hunter3"}},
                        headers=ADMIN).status_code == 200
    assert client.delete(path, headers=ADMIN).status_code == 204
    rows = all_rows("SELECT * FROM di.audit WHERE object_type='connection' AND object_id=:i ORDER BY id",
                    {"i": made["id"]})
    assert [r["action"] for r in rows] == ["connection.created", "connection.updated", "connection.deleted"]
    assert rows[1]["before"]["name"] == "Audited" and rows[1]["after"]["name"] == "Audited twice"
    assert rows[1]["after"]["secrets_changed"] == ["password"]
    assert "hunter" not in json.dumps(rows, default=str) and {r["actor"] for r in rows} == {"data_admin"}
