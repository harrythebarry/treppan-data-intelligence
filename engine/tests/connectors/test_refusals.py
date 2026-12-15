"""The connector portal refuses by default. One test for each refusal."""

import itertools
import socket
import threading

import httpx
import paramiko
import pytest
from cryptography.fernet import Fernet
from pydantic import SecretStr

from app import connectors
from app.connectors import Refused
from tests.conftest import as_persona

P = "/api/v1/integrations"
ADMIN = as_persona("data_admin")
LOOPBACK = "127.0.0.1"
NAMES = itertools.count()


@pytest.fixture(autouse=True)
def portal(monkeypatch):
    """A secret key, and a portal that lists nobody until a test says so."""
    from app.config import settings

    monkeypatch.setattr(settings(), "integration_secret_key",
                        SecretStr(Fernet.generate_key().decode()))
    monkeypatch.setattr(settings(), "connector_allowed_hosts", [])
    monkeypatch.setattr(settings(), "connector_host_keys", {})
    monkeypatch.setattr(settings(), "connector_root", None)


def listed(monkeypatch, *hosts, keys=None):
    from app.config import settings

    monkeypatch.setattr(settings(), "connector_allowed_hosts", list(hosts))
    monkeypatch.setattr(settings(), "connector_host_keys", keys or {})


def create(client, **body):
    response = client.post(P + "/connections", json=body, headers=ADMIN)
    assert response.status_code == 201, response.text
    return response.json()


def probe(client, made):
    return client.post(f"{P}/connections/{made['id']}/test", headers=ADMIN).json()


class Resolver:
    """socket.getaddrinfo as a name server the test controls; counts what it was asked."""

    def __init__(self, monkeypatch, answers):
        self.answers, self.asked = answers, []
        monkeypatch.setattr(socket, "getaddrinfo", self.lookup)

    def lookup(self, host, port, *args, **kwargs):
        self.asked.append(host)
        answer = self.answers[host]
        answer = answer.pop(0) if isinstance(answer, list) else answer
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (answer, port))]


# ---------------------------------------------------------------- hosts

def test_an_sftp_host_that_is_not_listed_is_refused(client):
    made = create(client, name="Unlisted SFTP", connector="sftp_extracts",
                  settings={"host": "sftp.example.ae", "username": "u", "remote_path": "/out"},
                  secrets={"password": "p"})
    result = probe(client, made)
    assert result["status"] == "failed" and result["detail"]["refused"] == "host_not_allowed"


def test_a_database_host_that_is_not_listed_is_refused(client, monkeypatch):
    listed(monkeypatch, "db.example.ae")
    made = create(client, name="Other database", connector="relational_db",
                  settings={"engine": "postgresql", "host": "other.example.ae", "port": 5432,
                            "database": "d", "username": "u"}, secrets={"password": "p"})
    result = probe(client, made)
    assert result["detail"]["refused"] == "host_not_allowed"


def test_a_listed_host_on_another_port_is_refused(monkeypatch):
    listed(monkeypatch, "db.example.ae:5432")
    Resolver(monkeypatch, {"db.example.ae": "10.0.0.5"})
    assert connectors.vet_target("db.example.ae", 5432).address == "10.0.0.5"
    with pytest.raises(Refused) as refused:
        connectors.vet_target("db.example.ae", 22)  # an arbitrary TCP target on a listed host
    assert refused.value.code == "host_not_allowed"


def test_a_listed_name_that_resolves_to_a_forbidden_address_is_refused(monkeypatch):
    listed(monkeypatch, "metadata.example.ae", "multi.example.ae")
    Resolver(monkeypatch, {"metadata.example.ae": "169.254.169.254",
                           "multi.example.ae": "0.0.0.0"})
    for name in ("metadata.example.ae", "multi.example.ae"):
        with pytest.raises(Refused) as refused:
            connectors.vet_target(name, 443)
        assert refused.value.code == "address_refused"


def test_a_name_is_resolved_once_and_the_connection_goes_to_the_address_checked(monkeypatch):
    """A second answer from the name server (rebinding) is never asked for or used."""
    listed(monkeypatch, "erp.example.ae")
    names = Resolver(monkeypatch, {"erp.example.ae": ["10.0.0.7", "169.254.169.254"]})
    seen = []

    def answer(request):
        seen.append(request)
        return httpx.Response(200, json={})

    monkeypatch.setattr(connectors, "HTTP_TRANSPORT", httpx.MockTransport(answer))
    response = connectors.http_send("GET", "https://erp.example.ae/health")
    assert response.status_code == 200 and names.asked == ["erp.example.ae"]
    assert seen[0].url.host == "10.0.0.7"
    assert seen[0].headers["host"] == "erp.example.ae"


# ---------------------------------------------------------------- urls

@pytest.mark.parametrize("url", [
    "https://evil.example.com/steal",              # not listed
    "https://erp.example.ae@evil.example.com/x",   # the listed name as a user name
    "https://user:pw@erp.example.ae/x",            # credentials in the address
    "ftp://erp.example.ae/x",                      # not http(s)
    "file:///etc/passwd",
])
def test_an_arbitrary_url_is_refused(monkeypatch, url):
    listed(monkeypatch, "erp.example.ae")
    Resolver(monkeypatch, {"erp.example.ae": "10.0.0.7", "evil.example.com": "10.0.0.9"})
    sent = []
    monkeypatch.setattr(connectors, "HTTP_TRANSPORT",
                        httpx.MockTransport(lambda r: sent.append(r) or httpx.Response(200)))
    with pytest.raises(Refused):
        connectors.http_send("GET", url)
    assert sent == []


def test_a_test_path_cannot_change_the_host(client, monkeypatch):
    listed(monkeypatch, "api.example.ae")
    Resolver(monkeypatch, {"api.example.ae": "10.0.0.7", "evil.example.com": "10.0.0.9"})
    sent = []
    monkeypatch.setattr(connectors, "HTTP_TRANSPORT",
                        httpx.MockTransport(lambda r: sent.append(r) or httpx.Response(200)))
    made = create(client, name="Sneaky path", connector="rest_api",
                  settings={"base_url": "https://api.example.ae", "health_path": "@evil.example.com"})
    result = probe(client, made)
    assert result["detail"]["refused"] == "url_not_allowed" and sent == []
    fine = create(client, name="Plain path", connector="rest_api",
                  settings={"base_url": "https://api.example.ae", "health_path": "/health"})
    assert probe(client, fine)["status"] == "ok" and sent[0].url.path == "/health"


def test_http_is_refused_in_production(monkeypatch):
    from app.config import settings

    listed(monkeypatch, "erp.example.ae")
    Resolver(monkeypatch, {"erp.example.ae": "10.0.0.7"})
    monkeypatch.setattr(settings(), "app_env", "production")
    with pytest.raises(Refused) as refused:
        connectors.http_send("GET", "http://erp.example.ae/health")
    assert refused.value.code == "url_not_allowed"


def test_an_unlisted_http_connector_is_refused_through_the_portal(client, monkeypatch):
    listed(monkeypatch)
    made = create(client, name="Oracle Fusion", connector="oracle_fusion",
                  settings={"base_url": "https://pod.fa.example.oraclecloud.com",
                            "username": "u"}, secrets={"password": "p"})
    assert probe(client, made)["detail"]["refused"] == "host_not_allowed"


# ---------------------------------------------------------------- ssh host keys

class Sftp(paramiko.SFTPServerInterface):
    def list_folder(self, path):
        return []


class SshServer(paramiko.ServerInterface):
    """A real SSH server on loopback that records whether anyone tried to sign in."""

    def __init__(self):
        self.key = paramiko.Ed25519Key.generate() if hasattr(
            paramiko.Ed25519Key, "generate") else paramiko.RSAKey.generate(2048)
        self.signins = []
        self.listener = socket.socket()
        self.listener.bind((LOOPBACK, 0))
        self.listener.listen(4)
        self.port = self.listener.getsockname()[1]
        threading.Thread(target=self.serve, daemon=True).start()

    def serve(self):
        while True:
            try:
                connection, _ = self.listener.accept()
            except OSError:
                return
            transport = paramiko.Transport(connection)
            transport.add_server_key(self.key)
            transport.set_subsystem_handler("sftp", paramiko.SFTPServer, Sftp)
            try:
                transport.start_server(server=self)
            except (paramiko.SSHException, EOFError, OSError):
                transport.close()

    def get_allowed_auths(self, username):
        return "password"

    def check_auth_password(self, username, password):
        self.signins.append(username)
        return paramiko.AUTH_SUCCESSFUL

    def check_channel_request(self, kind, chanid):
        return paramiko.OPEN_SUCCEEDED

    def pin(self):
        return f"{self.key.get_name()} {self.key.get_base64()}"

    def close(self):
        self.listener.close()


@pytest.fixture
def ssh():
    server = SshServer()
    yield server
    server.close()


def sftp_connection(client, port):
    return create(client, name=f"Pinned SFTP {next(NAMES)}", connector="sftp_extracts",
                  settings={"host": LOOPBACK, "port": port, "username": "treppan",
                            "remote_path": "/out"}, secrets={"password": "pw-never-sent"})


def test_an_sftp_host_whose_key_does_not_match_is_refused_before_any_sign_in(
        client, monkeypatch, ssh):
    other = SshServer()
    try:
        listed(monkeypatch, LOOPBACK, keys={LOOPBACK: other.pin()})
        result = probe(client, sftp_connection(client, ssh.port))
    finally:
        other.close()
    assert result["status"] == "failed" and result["detail"]["refused"] == "host_key_mismatch"
    assert ssh.signins == []  # the password was never sent
    assert "pw-never-sent" not in str(result)


def test_an_sftp_host_with_no_pinned_key_is_refused(client, monkeypatch, ssh):
    listed(monkeypatch, LOOPBACK)
    result = probe(client, sftp_connection(client, ssh.port))
    assert result["detail"]["refused"] == "host_key_missing" and ssh.signins == []


def test_an_sftp_host_whose_key_matches_is_reached_by_pin_or_fingerprint(
        client, monkeypatch, ssh):
    import base64
    import hashlib

    fingerprint = "SHA256:" + base64.b64encode(
        hashlib.sha256(ssh.key.asbytes()).digest()).decode().rstrip("=")
    for pin in (ssh.pin(), fingerprint):
        listed(monkeypatch, LOOPBACK, keys={LOOPBACK: pin})
        made = sftp_connection(client, ssh.port)
        result = probe(client, made)
        assert result["status"] == "ok", result
        client.delete(f"{P}/connections/{made['id']}", headers=ADMIN)
    assert ssh.signins == ["treppan", "treppan"]


# ---------------------------------------------------------------- the mounted folder

def make_load(folder):
    folder.mkdir(parents=True)
    (folder / "load.yaml").write_text("as_of: 2026-01-01\n")
    return folder


def test_a_folder_outside_the_mounted_folder_is_refused(client, monkeypatch, tmp_path):
    from app.config import settings

    root, outside = tmp_path / "mount", tmp_path / "elsewhere"
    root.mkdir()
    make_load(outside / "load_1")
    monkeypatch.setattr(settings(), "connector_root", root)
    for path in (str(outside), str(root / ".." / "elsewhere"), "../elsewhere", "/etc"):
        made = create(client, name=f"Outside {abs(hash(path))}", connector="extract_folder",
                      settings={"path": path})
        result = probe(client, made)
        assert result["status"] == "failed" and result["detail"]["refused"] == "path_outside_root"
        sync = client.post(f"{P}/connections/{made['id']}/sync", headers=ADMIN)
        assert sync.status_code == 202  # queued; the job below must fail
    with pytest.raises(Refused):
        connectors.folder_path({"path": str(outside)})


def test_a_symlink_inside_the_folder_to_somewhere_else_is_refused(tmp_path, monkeypatch):
    from app.config import settings

    root, outside = tmp_path / "mount", tmp_path / "elsewhere"
    root.mkdir()
    make_load(outside / "load_secret")
    (root / "door").symlink_to(outside, target_is_directory=True)
    monkeypatch.setattr(settings(), "connector_root", root)
    with pytest.raises(Refused) as refused:
        connectors.folder_path({"path": "door"})
    assert refused.value.code == "path_outside_root"
    # A real folder holding a link to a load folder outside, and a load folder holding a link to a file.
    inner = root / "loads"
    inner.mkdir()
    (inner / "load_linked").symlink_to(outside / "load_secret", target_is_directory=True)
    make_load(inner / "load_ok")
    (outside / "stolen.csv").write_text("a,b\n")
    (inner / "load_ok" / "gl_entries.csv").symlink_to(outside / "stolen.csv")
    make_load(inner / "load_clean")
    readable, refused_names = connectors.load_folders(connectors.folder_path({"path": "loads"}))
    assert [p.name for p in readable] == ["load_clean"]
    assert sorted(refused_names) == ["load_linked", "load_ok"]


def test_remote_file_names_are_cleaned_before_anything_is_collected(client, monkeypatch, tmp_path):
    """Names that climb out, hide or carry odd characters are never listed, so never written."""
    from app.config import settings

    root = tmp_path / "mount"
    root.mkdir()
    monkeypatch.setattr(settings(), "connector_root", root)
    names = ["load_1", "../escape", "..", ".hidden", "a/b", "a\\b", "x\x00y", "ok name.csv", ""]

    class Listing:
        def listdir_attr(self, path):
            import stat as modes

            out = []
            for name in names:
                attributes = paramiko.SFTPAttributes()
                attributes.filename = name
                attributes.st_mode = modes.S_IFDIR | 0o755
                out.append(attributes)
            return out

    assert [n for n, _ in connectors.remote_listing(Listing(), "/out")] == ["load_1", "ok name.csv"]
    for path in ("/out/../etc", "out", "/out\\x", "/a/./b"):
        with pytest.raises(Exception, match="remote folder"):
            connectors.clean_remote_path(path)
    assert connectors.clean_remote_path("/out//finance/") == "/out/finance"
    made = client.post(P + "/connections", headers=ADMIN, json={
        "name": "Dotdot", "connector": "sftp_extracts", "secrets": {"password": "p"},
        "settings": {"host": "h.example.ae", "username": "u", "remote_path": "/out/../etc"}})
    assert made.status_code == 422


# ---------------------------------------------------------------- what is switched on

def test_in_production_only_files_and_sftp_are_on_unless_more_are_listed(monkeypatch):
    from app.config import settings

    assert all(c["enabled"] for c in connectors.catalogue())  # development: everything
    monkeypatch.setattr(settings(), "app_env", "production")
    on = {c["id"] for c in connectors.catalogue() if c["enabled"]}
    assert on == {"extract_folder", "sftp_extracts", "bank_sftp"}
    with pytest.raises(Refused) as refused:
        connectors.check_settings("rest_api", {"base_url": "https://api.example.ae"}, {})
    assert refused.value.code == "connector_off"
    monkeypatch.setenv("CONNECTOR_ENABLED_TYPES", '["rest_api"]')
    assert connectors.type_enabled("rest_api") and not connectors.type_enabled("oracle_ebs")
    connectors.check_settings("rest_api", {"base_url": "https://api.example.ae"}, {})
