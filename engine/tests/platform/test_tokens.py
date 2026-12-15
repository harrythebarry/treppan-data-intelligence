"""The person token and the service token are checked exactly as docs/ARCHITECTURE.md section
3.1 and 3.4 say. No database is needed."""

import time

import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from app.platform.auth import (
    ReplayCache,
    Unauthenticated,
    replays,
    verify_internal_token,
    verify_person_token,
)
from tests.conftest import BRAIN_KEY, person_token

PEM = BRAIN_KEY.public_key().public_bytes(
    serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo).decode()
PATH = "/api/data/v1/kpis"
GROUP = [{"role": "cfo", "at": "group", "ref": None}]


def verify(token, method="GET", path=PATH, **kwargs):
    return verify_person_token(token, method, path, PEM, **kwargs)


def test_a_valid_token_gives_its_claims():
    claims = verify(person_token("p-1", "GET", PATH, pos=GROUP, perms=["data.kpis:certify"]))
    assert claims["sub"] == "p-1" and claims["pos"] == GROUP


@pytest.mark.parametrize("change", [
    {"aud": "someone-else"}, {"iss": "not-brain"}, {"sub": None}, {"jti": None}, {"mth": None},
    {"pth": None}, {"exp": None}, {"iat": None}, {"sub": "system:lens"},
    {"sub": "service:brain"}, {"pos": [{"role": "cfo", "at": "planet", "ref": None}]},
    {"pos": "group"}, {"perms": "data.access:manage"},
])
def test_a_token_missing_or_misstating_a_claim_is_refused(change):
    claims = {"pos": GROUP} | change
    sub = claims.pop("sub", "p-1")
    with pytest.raises(Unauthenticated):
        verify(person_token(sub, "GET", PATH, **claims))


def test_a_token_for_another_method_or_path_is_refused():
    with pytest.raises(Unauthenticated):
        verify(person_token("p-1", "GET", PATH), method="POST")
    with pytest.raises(Unauthenticated):
        verify(person_token("p-1", "GET", PATH), path=PATH + "/AR_OPEN")
    with pytest.raises(Unauthenticated):
        verify(person_token("p-1", "GET", PATH + "?limit=5"))


def test_expired_long_lived_and_future_tokens_are_refused():
    now = int(time.time())
    with pytest.raises(Unauthenticated):
        verify(person_token("p-1", "GET", PATH, iat=now - 120, exp=now - 60))
    with pytest.raises(Unauthenticated):
        verify(person_token("p-1", "GET", PATH, iat=now, exp=now + 61))
    with pytest.raises(Unauthenticated):
        verify(person_token("p-1", "GET", PATH, iat=now + 30, exp=now + 60))
    assert verify(person_token("p-1", "GET", PATH, iat=now, exp=now + 60))


def test_a_replayed_token_is_refused_inside_its_life():
    token = person_token("p-1", "GET", PATH)
    verify(token)
    with pytest.raises(Unauthenticated, match="used already"):
        verify(token)


def test_an_invalid_token_does_not_use_up_its_id():
    cache = ReplayCache()
    assert cache.check_and_add("a", time.time() + 60, time.time())
    assert not cache.check_and_add("a", time.time() + 60, time.time())
    assert cache.check_and_add("a", time.time() + 60, time.time() + 120)  # its life has passed
    token = person_token("p-2", "GET", PATH, jti="kept-for-later")
    with pytest.raises(Unauthenticated):
        verify(token, path="/elsewhere")
    assert verify(token)["jti"] == "kept-for-later"
    replays.clear()


def test_another_key_or_algorithm_is_refused():
    other = Ed25519PrivateKey.generate()
    with pytest.raises(Unauthenticated):
        verify(person_token("p-1", "GET", PATH, key=other))
    claims = {"iss": "brain", "aud": "data-engine", "sub": "p-1", "iat": int(time.time()),
              "exp": int(time.time()) + 30, "jti": "h", "mth": "GET", "pth": PATH}
    with pytest.raises(Unauthenticated):
        verify(jwt.encode(claims, "a-shared-secret-that-is-long-enough!", algorithm="HS256"))
    with pytest.raises(Unauthenticated):
        verify("not.a.token")
    with pytest.raises(Unauthenticated, match="no key"):
        verify_person_token(person_token("p-1", "GET", PATH), "GET", PATH, "")


def test_service_and_person_tokens_are_not_interchangeable():
    service = person_token("brain", "POST", "/internal/v1/outbox:claim",
                           audience="data-engine-internal")
    assert verify_internal_token(service, "POST", "/internal/v1/outbox:claim", PEM)
    person = person_token("p-1", "POST", "/internal/v1/outbox:claim")
    with pytest.raises(Unauthenticated):
        verify_internal_token(person, "POST", "/internal/v1/outbox:claim", PEM)
    elsewhere = person_token("brain", "POST", "/internal/v1/outbox:ack",
                             audience="data-engine-internal")
    with pytest.raises(Unauthenticated):
        verify_internal_token(elsewhere, "POST", "/internal/v1/outbox:claim", PEM)
    unbound = person_token("brain", "GET", "/x", audience="data-engine-internal", mth=None,
                           pth=None, jti=None)
    assert verify_internal_token(unbound, "GET", "/internal/v1/health", PEM)


def _pem_of(key) -> str:
    return key.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo).decode()


@pytest.mark.parametrize("joined", [lambda a, b: a + b, lambda a, b: b.strip() + "\n\n" + a.strip()])
def test_during_a_rotation_both_public_keys_are_accepted_and_no_other(joined):
    """The key is changed without signing anybody out: the engine holds the old and the new one for a while."""
    new = _pem_of(Ed25519PrivateKey.generate())
    both, now = joined(PEM, new), int(time.time())
    assert verify_person_token(person_token("p-1", "GET", PATH, pos=GROUP), "GET", PATH, both)["sub"] == "p-1"
    with pytest.raises(Unauthenticated):           # the old key is gone: what it signed is refused
        verify_person_token(person_token("p-1", "GET", PATH, pos=GROUP), "GET", PATH, new)
    with pytest.raises(Unauthenticated):           # a second key relaxes nothing else
        verify_person_token(person_token("p-1", "GET", PATH, iat=now - 120, exp=now - 60), "GET", PATH, both)
