"""The same questions through Brain: signed in at devbrain, passed on by its forwarder with the token it signs for that
person and that call. What comes back is what the engine answers the person directly."""

import asyncio
import sys
from pathlib import Path

import httpx
import pytest

from app.main import app as engine_app
from app.platform.routes import route_list
from tests.access_matrix.calls import READS, ask, call_of, changes, plain
from tests.access_matrix.people import ROLES
from tests.access_matrix.test_matrix import objects  # noqa: F401

BRAIN_SIDE = Path(__file__).resolve().parents[3] / "brain-side"
# What was asked a moment ago is in these answers (who has signed in, what was asked), so only the status is compared.
GROWS = ("/access/domains/receivables/who", "/audit")
ASKED = ("cfo", "recv", "lead", "emp", "data_admin")


@pytest.fixture
def devbrain(tmp_path, monkeypatch):
    """devbrain in this process, its engine the app under test, its signing key one made for this test."""
    monkeypatch.syspath_prepend(str(BRAIN_SIDE))
    try:
        from devbrain.main import create_app
        from devbrain.settings import DevBrainConfig
    except ImportError as error:
        pytest.skip(f"brain-side cannot be imported here: {error}")
    built = create_app(DevBrainConfig(
        engine_url="http://testserver", key_dir=tmp_path / "keys", db_path=":memory:", service_token="for-this-test",
        poll_outbox=False, engine_transport=httpx.ASGITransport(engine_app)))
    built.public_key = (tmp_path / "keys" / "public.pem").read_text()
    yield built
    for name in [m for m in sys.modules if m.split(".")[0] in ("devbrain", "data_proxy", "integration_api")]:
        del sys.modules[name]


def through(devbrain, questions):
    """[(role, method, engine path, sent)] -> the answers, each person signed in at devbrain."""
    async def run():
        out, tokens = [], {}
        async with httpx.AsyncClient(transport=httpx.ASGITransport(devbrain), base_url="http://brain") as browser:
            for role, method, path, sent in questions:
                if role not in tokens:
                    signed = await browser.post("/brain/dev/sign-in", json={"person": ROLES[role][1]})
                    assert signed.status_code == 200, signed.text
                    tokens[role] = signed.json()["access_token"]
                at = path.replace("/api/data/v1/", "/brain/data/v1/").replace("/api/v1/", "/brain/data/engine/v1/")
                headers = {"Authorization": f"Bearer {tokens[role]}"}
                if method != "GET":
                    headers |= {"Idempotency-Key": f"{role}{len(out)}", "If-Match": "1"}
                out.append(await browser.request(method, at, headers=headers, **sent))
        return out
    # While Brain asks, the engine trusts Brain's key; the direct calls beside it are signed with the tests' own.
    from app.config import settings

    with pytest.MonkeyPatch.context() as patched:
        for name in ("brain_token_public_key", "internal_token_public_key"):
            patched.setattr(settings(), name, devbrain.public_key)
        return asyncio.run(run())


def test_every_read_answers_through_the_forwarder_as_it_does_directly(devbrain, anonymous, objects):  # noqa: F811
    asked = []
    for route in route_list(engine_app):
        method, path = route["method"], route["path"]
        if route["access"] in ("internal", "public") or changes(method, path) or (method == "POST" and path not in READS):
            continue
        at, sent = call_of(method, path, objects)
        asked += [(role, method, at, sent) for role in ASKED]
    answers, different, kinds = through(devbrain, asked), [], set()
    for (role, method, path, sent), answer in zip(asked, answers, strict=True):
        direct = ask(anonymous, role, method, path, sent)
        kinds.add(answer.status_code)
        same = path.endswith(GROWS) or plain(answer) == plain(direct)
        if answer.status_code != direct.status_code or not same:
            different.append((role, method, path, answer.status_code, direct.status_code, answer.text[:160]))
    assert different == []
    assert len(asked) > 500 and {200, 403, 404} <= kinds


def test_brain_passes_on_nothing_it_should_not(devbrain, anonymous):
    """Brain's own routes into the engine, and somebody who is not signed in."""
    figures = "/api/data/v1/figures"
    refused = through(devbrain, [("cfo", "GET", "/api/data/v1/../../internal/v1/routes", {}),
                                 ("cfo", "POST", "/api/data/v1/outbox:claim", {"json": {}}),
                                 ("data_admin", "GET", figures, {"params": {"kpi": "FREE_CASH"}}),
                                 ("cfo", "GET", figures, {"params": {"kpi": "FREE_CASH"}})])
    assert [r.status_code for r in refused] == [404, 404, 403, 200]

    async def unsigned():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(devbrain), base_url="http://brain") as browser:
            return [await browser.get("/brain/data/v1/figures", params={"kpi": "FREE_CASH"}, headers=h)
                    for h in ({}, {"Authorization": "Bearer not-a-token"})] + [
                await browser.post("/brain/dev/sign-in", json={"person": "sami"})]       # switched off in Brain
    assert all(r.status_code in (401, 403, 404) for r in asyncio.run(unsigned()))
    assert anonymous.get(figures, params={"kpi": "FREE_CASH"}).status_code == 401
