"""A password sent to any route, in any wrong shape: never in the answer, the log or the audit. The routes are the live
list; each takes it as a field nobody knows, under the right field in the wrong type, as a list, as bare words and as
broken JSON."""

import json
from uuid import uuid4

import pytest

from app.config import settings
from app.main import app
from app.platform.routes import route_list
from tests.access.conftest import as_brain
from tests.leaks.conftest import audit_text, rows_text
from tests.leaks.reading import NOTHING, filled
from tests.leaks.test_main_flows import logged  # noqa: F401

SECRET = "hunter2-not-a-real-one"
WRITES = [r for r in route_list(app) if r["method"] in ("POST", "PUT", "PATCH", "DELETE")]
FIELDS = ("title", "name", "text", "settings", "secrets", "question", "instruction", "filters", "kpi", "kind", "reason",
          "datasets", "connector", "schedule", "value", "to", "evidence", "levels", "goal", "messages", "spec", "element")
WRONG = {
    "an unknown field": {"password": SECRET},
    "a word for an object": {f: SECRET for f in FIELDS},
    "a list for a word": {f: [SECRET] for f in FIELDS},
    "an object for a word": {f: {"password": SECRET} for f in FIELDS},
    "a list": [SECRET], "a word": SECRET,
}


def send(desk, who, method, path, content):
    headers = {**as_brain(who, method, path), "Idempotency-Key": uuid4().hex, "If-Match": "1",
               "Content-Type": "application/json"}
    return desk.anonymous.request(method, path, content=content, headers=headers)


@pytest.mark.parametrize("shape", [*WRONG, "broken JSON", "a form"])
def test_a_secret_in_the_wrong_shape_is_never_repeated(desk, logged, shape):  # noqa: F811
    body = {"broken JSON": '{"password": "%s"' % SECRET, "a form": f"password={SECRET}"}.get(shape) or json.dumps(WRONG[shape])
    said, answered = [], 0
    for route in WRITES:
        if route["path"].startswith("/internal"):
            continue
        path = filled(route["path"], {})[0]
        for who in ("rania", "nadia"):
            answer = send(desk, who, route["method"], path, body)
            assert answer.status_code < 500 or answer.status_code == 503, (route, answer.text)
            answered += answer.status_code == 422
            # A route that takes the words as words may keep them; a refusal and a bad answer never say them again.
            if SECRET in answer.text and answer.status_code >= 400:
                said.append((who, route["method"], route["path"], answer.text[:200]))
    assert answered > 60 and NOTHING
    assert said == []
    assert SECRET not in "\n".join(logged)
    assert SECRET not in audit_text(desk) and SECRET not in rows_text("SELECT * FROM di.audit")


def test_a_connection_s_secret_stays_in_its_box(desk, logged, monkeypatch):  # noqa: F811
    """Taken in the right shape it is kept sealed; a test that fails and a change that is refused do not say it."""
    from cryptography.fernet import Fernet
    from pydantic import SecretStr

    from app.db import one

    monkeypatch.setattr(settings(), "integration_secret_key", SecretStr(Fernet.generate_key().decode()))
    root = "/api/v1/integrations/connections"

    def post(path, body, method="POST"):
        return send(desk, "nadia", method, path, json.dumps(body))

    good = {"name": "The bank's folder", "connector": "sftp_extracts", "secrets": {"password": SECRET},
            "settings": {"host": "sftp.example.ae", "username": "u", "remote_path": "/out"}}
    made = post(root, good)
    assert made.status_code == 201, made.text
    here = f"{root}/{made.json()['id']}"
    answers = [made, post(f"{here}/test", {}),
               post(here, {"secrets": {"pasword": SECRET}}, "PATCH"),                       # the field's name mistyped
               post(here, {"secrets": {"password": {"value": SECRET}}}, "PATCH"),
               post(here, {"settings": {"password": SECRET}}, "PATCH"),                     # sent with the settings
               post(here, {"settings": {"host": f"sftp://u:{SECRET}@sftp.example.ae"}}, "PATCH"),
               post(root, {**good, "name": "Another", "settings": {**good["settings"], "password": SECRET}}),
               post(root, {**good, "connector": SECRET}), post(root, {**good, "schedule": SECRET}),
               desk.anonymous.get(here, headers=as_brain("nadia", "GET", here)),
               desk.anonymous.get(root, headers=as_brain("nadia", "GET", root))]
    for answer in answers:
        assert SECRET not in answer.text, (answer.status_code, answer.text[:300])
    assert one("SELECT count(*) AS n FROM ops.connections WHERE secrets IS NOT NULL")["n"] == 1
    assert SECRET not in rows_text("SELECT * FROM ops.connections") and SECRET not in audit_text(desk)
    assert "connection.created" in audit_text(desk) and SECRET not in "\n".join(logged)
