"""The person token and the internal service token Brain signs for the data engine.

`docs/ARCHITECTURE.md` section 3.1 is the contract: a JWT signed with Ed25519 (`alg: EdDSA`), sent as
`Authorization: Bearer <token>`. Signed by hand with `cryptography` (which Brain already installs through
`python-jose[cryptography]`; python-jose cannot sign EdDSA), so the package adds no dependency to Brain. The tests
verify every token with PyJWT to prove it is a standard JWT.

Claims of a person token: `iss`, `aud`, `sub`, `iat`, `exp` (at most 60 s after `iat`), `jti`, `mth`, `pth`,
`name`, `title`, `pos`, `perms`. A service token (`aud: data-engine-internal`) carries the same registered claims and
`mth`/`pth`, with `sub` naming the service and no person claims.
"""

from __future__ import annotations

import base64
import json
import time
import uuid
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

ISSUER = "brain"
PERSON_AUDIENCE = "data-engine"
SERVICE_AUDIENCE = "data-engine-internal"
MAX_TTL_SECONDS = 60
PositionAt = Literal["group", "company", "department", "project"]
POSITION_LEVELS: tuple[str, ...] = ("group", "company", "department", "project")


@dataclass(frozen=True)
class Position:
    """Where a person holds a role: `{"role", "at", "ref"}` in the token. `ref` is None at the group."""

    role: str
    at: PositionAt
    ref: str | None = None

    def __post_init__(self) -> None:
        if self.at not in POSITION_LEVELS:
            raise ValueError(f"position level must be one of {POSITION_LEVELS}")
        if self.at == "group" and self.ref is not None:
            raise ValueError("a group position has no ref")
        if self.at != "group" and not self.ref:
            raise ValueError(f"a {self.at} position needs the Brain id it is held at")

    def claim(self) -> dict[str, str | None]:
        return {"role": self.role, "at": self.at, "ref": self.ref}


@dataclass(frozen=True)
class PersonClaims:
    """Who is asking, as Brain knows them. Built by Brain for the signed-in person on every forwarded call."""

    id: str
    name: str
    title: str = ""
    positions: tuple[Position, ...] = ()
    perms: frozenset[str] = field(default_factory=frozenset)

    def __post_init__(self) -> None:
        if not self.id:
            raise ValueError("a person token needs the person's id")


def _b64url(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _segment(obj: dict) -> str:
    return _b64url(json.dumps(obj, separators=(",", ":"), sort_keys=True, ensure_ascii=False).encode("utf-8"))


def key_id(public_key: Ed25519PublicKey) -> str:
    """A short, stable id for a public key (the token's `kid`), so a key can be rotated with two keys trusted."""
    raw = public_key.public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    return _b64url(raw)[:16]


class TokenSigner:
    """Signs person and service tokens with Brain's Ed25519 private key. The engine holds only the public key."""

    def __init__(
        self,
        private_key: Ed25519PrivateKey,
        *,
        ttl_seconds: int = MAX_TTL_SECONDS,
        clock: Callable[[], float] = time.time,
        new_jti: Callable[[], str] = lambda: uuid.uuid4().hex,
    ) -> None:
        if not 0 < ttl_seconds <= MAX_TTL_SECONDS:
            raise ValueError(f"a token lives at most {MAX_TTL_SECONDS} seconds")
        self._key = private_key
        self._ttl = ttl_seconds
        self._clock = clock
        self._new_jti = new_jti
        self.kid = key_id(private_key.public_key())

    @classmethod
    def from_pem(cls, pem: bytes | str, **kwargs) -> TokenSigner:
        data = pem.encode("ascii") if isinstance(pem, str) else pem
        key = serialization.load_pem_private_key(data, password=None)
        if not isinstance(key, Ed25519PrivateKey):
            raise ValueError("the data engine signing key must be an Ed25519 private key")
        return cls(key, **kwargs)

    @classmethod
    def from_file(cls, path: str | Path, **kwargs) -> TokenSigner:
        return cls.from_pem(Path(path).read_bytes(), **kwargs)

    @property
    def public_key(self) -> Ed25519PublicKey:
        return self._key.public_key()

    def public_pem(self) -> bytes:
        return self.public_key.public_bytes(
            serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
        )

    def _sign(self, claims: dict) -> str:
        header = {"alg": "EdDSA", "typ": "JWT", "kid": self.kid}
        signing_input = f"{_segment(header)}.{_segment(claims)}"
        signature = self._key.sign(signing_input.encode("ascii"))
        return f"{signing_input}.{_b64url(signature)}"

    def _registered(self, *, sub: str, aud: str, method: str, path: str) -> dict:
        if not path.startswith("/"):
            raise ValueError("pth is an absolute path")
        if "?" in path:
            raise ValueError("pth carries no query string")
        now = int(self._clock())
        return {
            "iss": ISSUER,
            "aud": aud,
            "sub": sub,
            "iat": now,
            "exp": now + self._ttl,
            "jti": self._new_jti(),
            "mth": method.upper(),
            "pth": path,
        }

    def person_token(self, person: PersonClaims, *, method: str, path: str) -> str:
        """The token for one forwarded call: this person, this method, this engine path."""
        claims = self._registered(sub=person.id, aud=PERSON_AUDIENCE, method=method, path=path)
        claims.update(
            name=person.name,
            title=person.title,
            pos=[p.claim() for p in person.positions],
            perms=sorted(person.perms),
        )
        return self._sign(claims)

    def service_token(self, *, method: str, path: str, service: str = "brain") -> str:
        """The token for Brain's calls to the engine's `/internal/v1/...` routes (outbox, route list, health)."""
        return self._sign(self._registered(sub=f"service:{service}", aud=SERVICE_AUDIENCE, method=method, path=path))


def generate_private_key() -> Ed25519PrivateKey:
    return Ed25519PrivateKey.generate()


def private_pem(key: Ed25519PrivateKey) -> bytes:
    return key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())


def public_pem(key: Ed25519PrivateKey | Ed25519PublicKey) -> bytes:
    public = key.public_key() if isinstance(key, Ed25519PrivateKey) else key
    return public.public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)


def positions_from(raw: Iterable[dict]) -> tuple[Position, ...]:
    """Positions from plain dicts (`{"role", "at", "ref"}`), as a seed file or Brain's own query gives them."""
    return tuple(Position(role=str(p["role"]), at=p["at"], ref=p.get("ref")) for p in raw)
