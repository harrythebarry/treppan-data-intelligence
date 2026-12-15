from __future__ import annotations

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from data_proxy.token import (
    MAX_TTL_SECONDS,
    PersonClaims,
    Position,
    TokenSigner,
    positions_from,
    private_pem,
    public_pem,
)

NOW = 1_700_000_000


def signer(key: Ed25519PrivateKey | None = None, **kwargs) -> TokenSigner:
    return TokenSigner(key or Ed25519PrivateKey.generate(), clock=lambda: NOW, **kwargs)


def person() -> PersonClaims:
    return PersonClaims(
        id="acct-1",
        name="Test Person",
        title="Finance manager",
        positions=(Position("fc", "group"), Position("hod", "department", "dept-1")),
        perms=frozenset({"data.kpis:certify", "data.finance:read"}),
    )


def decode(token: str, sign: TokenSigner, audience: str = "data-engine") -> dict:
    return jwt.decode(token, sign.public_pem(), algorithms=["EdDSA"], audience=audience, issuer="brain",
                      options={"verify_exp": False})


def test_a_person_token_is_a_standard_eddsa_jwt_with_every_claim_of_section_3_1():
    s = signer()
    token = s.person_token(person(), method="get", path="/api/data/v1/boards")
    claims = decode(token, s)
    assert jwt.get_unverified_header(token) == {"alg": "EdDSA", "typ": "JWT", "kid": s.kid}
    assert claims["iss"] == "brain" and claims["aud"] == "data-engine" and claims["sub"] == "acct-1"
    assert claims["iat"] == NOW and claims["exp"] - claims["iat"] == MAX_TTL_SECONDS
    assert claims["mth"] == "GET" and claims["pth"] == "/api/data/v1/boards"
    assert claims["name"] == "Test Person" and claims["title"] == "Finance manager"
    assert claims["pos"] == [{"role": "fc", "at": "group", "ref": None},
                             {"role": "hod", "at": "department", "ref": "dept-1"}]
    assert claims["perms"] == ["data.finance:read", "data.kpis:certify"]
    assert isinstance(claims["jti"], str) and len(claims["jti"]) >= 16


def test_every_token_has_its_own_jti():
    s = signer()
    first = decode(s.person_token(person(), method="GET", path="/api/data/v1/home"), s)
    second = decode(s.person_token(person(), method="GET", path="/api/data/v1/home"), s)
    assert first["jti"] != second["jti"]


def test_a_service_token_is_addressed_to_the_internal_audience_and_names_no_person():
    s = signer()
    claims = decode(s.service_token(method="POST", path="/internal/v1/outbox:claim"), s, "data-engine-internal")
    assert claims["sub"] == "service:brain" and claims["mth"] == "POST" and claims["pth"] == "/internal/v1/outbox:claim"
    assert not {"name", "title", "pos", "perms"} & claims.keys()
    with pytest.raises(jwt.InvalidAudienceError):
        jwt.decode(s.service_token(method="GET", path="/internal/v1/routes"), s.public_pem(),
                   algorithms=["EdDSA"], audience="data-engine", options={"verify_exp": False})


def test_a_token_signed_by_another_key_does_not_verify():
    s, other = signer(), signer()
    with pytest.raises(jwt.InvalidSignatureError):
        decode(other.person_token(person(), method="GET", path="/api/data/v1/home"), s)


def test_the_token_expires_after_its_life():
    import time

    s = TokenSigner(Ed25519PrivateKey.generate(), clock=lambda: time.time() - 61)
    token = s.person_token(person(), method="GET", path="/api/data/v1/home")
    with pytest.raises(jwt.ExpiredSignatureError):
        jwt.decode(token, s.public_pem(), algorithms=["EdDSA"], audience="data-engine")


def test_a_life_over_sixty_seconds_or_a_path_with_a_query_is_refused():
    with pytest.raises(ValueError):
        signer(ttl_seconds=61)
    with pytest.raises(ValueError):
        signer().person_token(person(), method="GET", path="/api/data/v1/boards?x=1")
    with pytest.raises(ValueError):
        signer().person_token(person(), method="GET", path="api/data/v1/boards")


def test_positions_are_checked_where_they_are_built():
    with pytest.raises(ValueError):
        Position("cfo", "group", "co-1")
    with pytest.raises(ValueError):
        Position("lead", "project", None)
    with pytest.raises(ValueError):
        Position("lead", "team", "x")  # type: ignore[arg-type]
    assert positions_from([{"role": "lead", "at": "project", "ref": "prj-1"}]) == (Position("lead", "project", "prj-1"),)


def test_a_signer_loads_from_pem_and_publishes_only_the_public_half():
    key = Ed25519PrivateKey.generate()
    s = TokenSigner.from_pem(private_pem(key), clock=lambda: NOW)
    assert s.public_pem() == public_pem(key)
    assert b"PRIVATE" not in s.public_pem()
    decode(s.person_token(person(), method="GET", path="/api/data/v1/home"), s)
