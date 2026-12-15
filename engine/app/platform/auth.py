"""Sign-in: Brain's person token, the internal service token, and the development header.

The person token (docs/ARCHITECTURE.md section 3.1) is a JWT signed with Ed25519 (`EdDSA`),
sent as `Authorization: Bearer <token>`. Claims: iss `brain`, aud `data-engine`, sub, iat,
exp (at most 60 s after iat), jti (refused when seen again inside its life), mth and pth (the
method and the engine path, without the query string, this call is for), name, title, pos and
perms. Anything missing, expired, replayed or addressed to another call is refused.

The service token for `/internal/v1/*` is the same kind of JWT with aud `data-engine-internal`;
mth and pth are checked when present, jti when present.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Mapping
from functools import lru_cache

import jwt
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from cryptography.hazmat.primitives.serialization import load_pem_public_key

from app.platform.actor import Actor
from app.platform.errors import DataError
from app.platform.people import Identity, build_actor, dev_identity, preview_actor

ISSUER = "brain"
AUDIENCE = "data-engine"
INTERNAL_AUDIENCE = "data-engine-internal"
MAX_LIFETIME = 60
DEV_HEADER = "x-syncra-persona"
DEV_COOKIE = "syncra_persona"
PREVIEW_HEADER = "x-data-preview-as"
SERVICE_ID = "service:brain"
WRITE_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})


class Unauthenticated(DataError):
    def __init__(self, detail: str = "Sign in to continue."):
        super().__init__("unauthenticated", detail)


class ReplayCache:
    """Token ids seen inside their life. One process: run one API replica per cache, or move
    this to the database before scaling out (see harness/memory/kernel-api.md)."""

    def __init__(self):
        self._seen: dict[str, float] = {}
        self._lock = threading.Lock()

    def check_and_add(self, jti: str, expires: float, now: float) -> bool:
        """True the first time a jti is seen; False on a repeat."""
        with self._lock:
            if len(self._seen) > 1000:
                self._seen = {k: v for k, v in self._seen.items() if v >= now}
            if jti in self._seen and self._seen[jti] >= now:
                return False
            self._seen[jti] = expires
            return True

    def clear(self) -> None:
        with self._lock:
            self._seen.clear()


replays = ReplayCache()


@lru_cache(maxsize=4)
def public_key(pem: str) -> Ed25519PublicKey:
    key = load_pem_public_key(pem.encode())
    if not isinstance(key, Ed25519PublicKey):
        raise ValueError("the Brain token key must be an Ed25519 public key")
    return key


def key_texts(pem: str) -> list[str]:
    """The keys in a PEM text. During a rotation it holds two, the old and the new one after another."""
    end = "-----END PUBLIC KEY-----"
    return [part[part.index("-----BEGIN"):] + end + "\n" for part in pem.split(end) if "-----BEGIN" in part] or [pem]


def bearer(headers: Mapping) -> str | None:
    value = headers.get("authorization") or ""
    scheme, _, token = value.partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        return None
    return token.strip()


def _decode(token: str, pem: str, audience: str, required: list[str], leeway: int) -> dict:
    if not pem:
        raise Unauthenticated("The engine has no key to check sign-in.")
    try:
        header = jwt.get_unverified_header(token)
        if header.get("alg") != "EdDSA":
            raise Unauthenticated("The token is not signed as expected.")
        keys = [public_key(k) for k in key_texts(pem)]
        for i, key in enumerate(keys):
            try:
                return jwt.decode(token, key, algorithms=["EdDSA"], audience=audience,
                                  issuer=ISSUER, leeway=leeway,
                                  options={"require": required, "verify_iat": True})
            except jwt.InvalidSignatureError:       # another key signed it: only this is tried again
                if i == len(keys) - 1:
                    raise
        raise ValueError("no key")
    except Unauthenticated:
        raise
    except (jwt.PyJWTError, ValueError):
        raise Unauthenticated("The sign-in token is not valid.") from None


def _check_times(claims: dict, now: float, leeway: int) -> None:
    iat, exp = claims.get("iat"), claims.get("exp")
    if not isinstance(iat, int | float) or not isinstance(exp, int | float):
        raise Unauthenticated("The token has no valid times.")
    if exp <= iat or exp - iat > MAX_LIFETIME:
        raise Unauthenticated("The token lives too long.")
    if iat > now + leeway:
        raise Unauthenticated("The token is from the future.")


def _check_call(claims: dict, method: str, path: str, required: bool) -> None:
    if not required and "mth" not in claims and "pth" not in claims:
        return
    if claims.get("mth") != method.upper() or claims.get("pth") != path:
        raise Unauthenticated("The token is for another call.")


def _check_replay(claims: dict, now: float, required: bool) -> None:
    jti = claims.get("jti")
    if jti is None and not required:
        return
    if not isinstance(jti, str) or not jti:
        raise Unauthenticated("The token has no id.")
    if not replays.check_and_add(jti, float(claims["exp"]), now):
        raise Unauthenticated("The token was used already.")


def verify_person_token(token: str, method: str, path: str, pem: str, leeway: int = 5,
                        now: float | None = None) -> dict:
    """The claims of a valid person token for this call, or Unauthenticated."""
    now = time.time() if now is None else now
    claims = _decode(token, pem, AUDIENCE,
                     ["iss", "aud", "sub", "iat", "exp", "jti", "mth", "pth"], leeway)
    _check_times(claims, now, leeway)
    _check_call(claims, method, path, required=True)
    sub = claims.get("sub")
    if not isinstance(sub, str) or not sub or sub.startswith(("system:", "service:")):
        raise Unauthenticated("The token names no person.")
    try:
        Identity.from_claims(claims)
    except (KeyError, TypeError, ValueError):
        raise Unauthenticated("The token's positions are not valid.") from None
    _check_replay(claims, now, required=True)
    return claims


def verify_internal_token(token: str, method: str, path: str, pem: str, leeway: int = 5,
                          now: float | None = None) -> dict:
    now = time.time() if now is None else now
    claims = _decode(token, pem, INTERNAL_AUDIENCE, ["iss", "aud", "iat", "exp"], leeway)
    _check_times(claims, now, leeway)
    _check_call(claims, method, path, required=False)
    _check_replay(claims, now, required=False)
    return claims


def service_actor() -> Actor:
    return Actor(id=SERVICE_ID, name="Brain", title="Service", kind="service")


def authenticate(method: str, path: str, headers: Mapping, cookies: Mapping, cfg) -> Actor:
    """The actor for a request to the person APIs, or Unauthenticated / DataError.

    In `brain` mode only a person token is accepted. In `dev` mode (local and test only) a
    person token is accepted too, and otherwise the development header or cookie names a
    seeded persona."""
    token = bearer(headers)
    if token is not None:
        claims = verify_person_token(token, method, path, cfg.public_key_pem(),
                                     cfg.token_leeway_seconds)
        actor = build_actor(Identity.from_claims(claims))
    elif cfg.auth_mode == "dev" and cfg.app_env in ("local", "test"):
        chosen = headers.get(DEV_HEADER) or cookies.get(DEV_COOKIE)
        if not chosen:
            raise Unauthenticated()
        identity = dev_identity(chosen)
        if identity is None:
            raise UnknownPersona()
        actor = build_actor(identity)
    else:
        raise Unauthenticated()
    return with_preview(actor, headers.get(PREVIEW_HEADER), method)


def authenticate_internal(method: str, path: str, headers: Mapping, cfg) -> Actor:
    token = bearer(headers)
    if token is None:
        raise Unauthenticated()
    verify_internal_token(token, method, path, cfg.internal_key_pem(), cfg.token_leeway_seconds)
    return service_actor()


def with_preview(actor: Actor, role_id: str | None, method: str) -> Actor:
    """X-Data-Preview-As: honoured only for an actor holding `admin`; writes are refused."""
    if not role_id:
        return actor
    if "admin" not in actor.parts:
        raise DataError("forbidden", "Only a Data administrator may preview a role.")
    previewed = preview_actor(actor, role_id)
    if previewed is None:
        raise DataError("not_found", "That role cannot be previewed.")
    if method.upper() in WRITE_METHODS:
        raise DataError("forbidden", "Nothing can be changed while previewing a role.")
    return previewed


class UnknownPersona(DataError):
    """The development header named nobody. The engine API keeps its earlier 400 answer."""

    def __init__(self):
        super().__init__("unauthenticated", "Unknown person.", status=400)
        self.code = "unknown_persona"
