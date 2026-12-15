"""Every route declares what it needs, and every route answers 401 to a caller with no
credentials before it runs (docs/ARCHITECTURE.md sections 3.1 and 5)."""

import re

import pytest

from app.config import settings
from app.platform.routes import route_list, undeclared
from tests.conftest import as_persona, person_headers, service_headers

GROUP = [{"role": "cfo", "at": "group", "ref": None}]


@pytest.fixture
def brain_mode(monkeypatch):
    monkeypatch.setattr(settings(), "auth_mode", "brain")


def concrete(path):
    return re.sub(r"\{[^}]+\}", "00000000-0000-0000-0000-000000000000", path)


def call(client, method, path, headers=None):
    kwargs = {"headers": headers or {}}
    if method in ("POST", "PUT", "PATCH"):
        kwargs["json"] = {}
    return client.request(method, path, **kwargs)


def test_every_route_declares_what_it_needs(client):
    from app.main import app

    assert undeclared(app) == []
    rows = route_list(app)
    assert len(rows) > 90
    assert {r["access"] for r in rows if r["path"].startswith("/internal/v1/")} == {"internal"}
    public = {(r["method"], r["path"]) for r in rows if r["access"] == "public"}
    assert public == {("GET", "/api/v1/health/live"), ("GET", "/api/v1/health/ready"),
                      ("GET", "/metrics")}


def test_a_route_without_a_declaration_is_found_and_refused(client):
    from fastapi import APIRouter, FastAPI

    from app.platform.access import signed_in
    from app.platform.routes import declare

    router = APIRouter()

    @router.get("/open")
    def open_route():
        return {}

    app = FastAPI()
    app.include_router(router, prefix="/api/data/v1")
    assert undeclared(app) == ["GET /api/data/v1/open"]
    with pytest.raises(LookupError):
        declare(router, {})
    with pytest.raises(LookupError):
        declare(router, {("GET", "/open"): signed_in(), ("GET", "/gone"): signed_in()})


def test_every_route_answers_401_with_no_credentials(anonymous):
    from app.main import app

    checked = 0
    for row in route_list(app):
        if row["access"] == "public":
            continue
        response = call(anonymous, row["method"], concrete(row["path"]))
        assert response.status_code == 401, (row, response.text[:200])
        checked += 1
    assert checked > 90


def test_every_route_answers_401_to_a_bad_token_in_brain_mode(anonymous, brain_mode):
    from app.main import app

    for row in route_list(app):
        if row["access"] == "public":
            continue
        path = concrete(row["path"])
        # A good token for another call, and the dev header, are both refused.
        headers = person_headers("cfo-person", "GET", "/api/v1/other", pos=GROUP)
        headers.update(as_persona("cfo"))
        response = call(anonymous, row["method"], path, headers)
        assert response.status_code == 401, (row, response.text[:200])


def test_public_routes_need_no_sign_in_and_show_no_data(anonymous):
    live = anonymous.get("/api/v1/health/live")
    assert live.status_code == 200 and live.json()["status"] == "ok"
    ready = anonymous.get("/api/v1/health/ready").json()
    assert set(ready) == {"status", "database", "data", "chat_configured",
                          "embeddings_configured"}


def test_the_product_api_answers_problem_json(anonymous):
    response = anonymous.get("/api/data/v1/kpis")
    assert response.status_code == 401
    assert response.headers["content-type"].startswith("application/problem+json")
    assert response.json()["code"] == "unauthenticated"
    legacy = anonymous.get("/api/v1/me")
    assert legacy.status_code == 401 and legacy.json()["error"]["code"] == "unauthenticated"


def test_a_person_token_signs_in_once_for_its_call(anonymous, brain_mode):
    headers = person_headers("brain-cfo", "GET", "/api/v1/me", pos=GROUP, name="Group CFO")
    response = anonymous.get("/api/v1/me", headers=headers)
    assert response.status_code == 200
    assert response.json()["person"]["id"] == "brain-cfo"
    assert anonymous.get("/api/v1/me", headers=headers).status_code == 401  # replayed
    elsewhere = person_headers("brain-cfo", "GET", "/api/v1/filters", pos=GROUP)
    assert anonymous.get("/api/v1/me", headers=elsewhere).status_code == 401
    posted = person_headers("brain-cfo", "GET", "/api/v1/me", pos=GROUP)
    assert anonymous.post("/api/v1/me", headers=posted, json={}).status_code == 401


def test_a_token_person_with_no_mapping_sees_nothing(anonymous, brain_mode):
    """Fail closed: before mappings and roles exist, a company position opens no rows."""
    company = [{"role": "head", "at": "company", "ref": "brain-company-1"}]
    headers = person_headers("brain-head", "GET", "/api/v1/filters", pos=company)
    body = anonymous.get("/api/v1/filters", headers=headers).json()
    assert body["businesses"] == [] and body["projects"] == []
    group = person_headers("brain-ceo", "GET", "/api/v1/filters", pos=GROUP)
    assert anonymous.get("/api/v1/filters", headers=group).json()["businesses"]


def test_the_dev_header_is_refused_in_brain_mode(anonymous, brain_mode):
    assert anonymous.get("/api/v1/me", headers=as_persona("cfo")).status_code == 401
    anonymous.cookies.set("syncra_persona", "cfo")
    try:
        assert anonymous.get("/api/v1/me").status_code == 401
    finally:
        anonymous.cookies.clear()


def test_internal_routes_take_only_the_service_token(anonymous):
    path = "/internal/v1/routes"
    assert anonymous.get(path, headers=as_persona("cfo")).status_code == 401
    person = person_headers("brain-cfo", "GET", path, pos=GROUP)
    assert anonymous.get(path, headers=person).status_code == 401
    response = anonymous.get(path, headers=service_headers("GET", path))
    assert response.status_code == 200
    items = response.json()["items"]
    assert {"method": "GET", "path": "/api/v1/me", "access": "signed_in"} in items
    assert all(not i["path"].startswith("/internal") for i in items)
    assert all(i["access"] != "public" for i in items)
    # A service token is not a person.
    me = anonymous.get("/api/v1/me", headers=service_headers("GET", "/api/v1/me"))
    assert me.status_code == 401


def test_metrics_are_public_counts_with_no_figure_or_person(anonymous):
    anonymous.get("/api/v1/me")
    body = anonymous.get("/metrics")
    assert body.status_code == 200 and body.headers["content-type"].startswith("text/plain")
    text = body.text
    assert 'tdi_http_requests_total{status="401"}' in text
    for name in ("tdi_load_last_run_ok 1", "tdi_load_last_success_timestamp_seconds",
                 "tdi_controls_failed", "tdi_job_queue_oldest_age_seconds", "tdi_database_up 1"):
        assert name in text
    assert "cfo" not in text and "AED" not in text and "_aed" not in text


def test_the_request_log_names_actor_route_scope_and_load_but_no_values(client, caplog):
    import json
    import logging

    with caplog.at_level(logging.INFO, logger="syncra.api"):
        client.get("/api/v1/filters/values", params={"dimension": "business",
                                                     "business": "Hospitality"},
                   headers=as_persona("hospitality_head"))
    lines = [json.loads(r.message) for r in caplog.records if r.message.startswith("{")]
    line = next(entry for entry in lines if entry["event"] == "request")
    assert line["actor"] == "hospitality_head" and line["route"] == "/api/v1/filters/values"
    assert line["scope_hash"] and line["load"] and line["status"] == 200
    assert "Hospitality" not in json.dumps(line)
