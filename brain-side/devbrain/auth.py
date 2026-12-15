"""devbrain's sign-in: Brain's session routes, and a development-only "choose a seeded person" sign-in.

Brain's routes, same paths and shapes (`docs-api/API.md`, "One sign-in for every tab"):

    POST   /api/v1/auth/refresh   {refresh_token?} or the `brain_refresh` cookie -> TokenResponse; 401 otherwise
    DELETE /api/v1/auth/session   204, expires the cookie; no sign-in needed
    GET    /api/v1/auth/me        the signed-in person (Bearer)

Development only (no Brain has these):

    GET    /brain/dev/people      [{id, name, title, initials, active, positions, perms}]: the seeded people
    POST   /brain/dev/sign-in     {person} (or {person_id}) -> TokenResponse and the `brain_refresh` cookie

Both answer the header `X-Devbrain-Development` saying they are development sign-in only.

Tokens are opaque random strings held in SQLite: access 15 minutes, refresh 7 days, refresh rotated on use.
"""

# No `from __future__ import annotations` here: the routes' dependencies are made inside the factory, and FastAPI
# must see their annotations as objects, not strings it cannot resolve outside the factory.

import secrets
import time
from typing import Annotated

from fastapi import APIRouter, Body, Cookie, Depends, Header, HTTPException, Response
from pydantic import BaseModel

from .seed import Seed, SeedPerson
from .settings import DevBrainConfig
from .store import Store

COOKIE = "brain_refresh"
NOT_VALID = "Could not validate credentials"
DEV_NOTICE = "Development sign-in (devbrain). This screen does not exist in Brain."
DEV_HEADER = "X-Devbrain-Development"


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int


class SignInRequest(BaseModel):
    """`{"person": id}` (what the web app sends); `{"person_id": id}` is read too."""

    person: str | None = None
    person_id: str | None = None

    @property
    def id(self) -> str:
        return self.person or self.person_id or ""


class RefreshRequest(BaseModel):
    refresh_token: str | None = None


class Sessions:
    def __init__(self, store: Store, seed: Seed, config: DevBrainConfig) -> None:
        self.store, self.seed, self.config = store, seed, config

    def issue(self, person_id: str) -> TokenResponse:
        access, refresh = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
        now = time.time()
        access_life = self.config.access_minutes * 60
        with self.store.tx() as db:
            db.execute("DELETE FROM sessions WHERE expires_at < ?", (now,))
            db.execute("INSERT INTO sessions VALUES (?, 'access', ?, ?)", (access, person_id, now + access_life))
            db.execute("INSERT INTO sessions VALUES (?, 'refresh', ?, ?)",
                       (refresh, person_id, now + self.config.refresh_days * 86400))
        return TokenResponse(access_token=access, refresh_token=refresh, expires_in=access_life)

    def person_for(self, token: str | None, kind: str) -> SeedPerson | None:
        if not token:
            return None
        row = self.store.row("SELECT person_id, expires_at FROM sessions WHERE token = ? AND kind = ?", (token, kind))
        if row is None or row["expires_at"] < time.time():
            return None
        person = self.seed.people.get(row["person_id"])
        return person if person is not None and person.active else None

    def revoke(self, token: str) -> None:
        with self.store.tx() as db:
            db.execute("DELETE FROM sessions WHERE token = ?", (token,))

    def set_cookie(self, response: Response, refresh: str) -> None:
        response.set_cookie(COOKIE, refresh, httponly=True, secure=self.config.secure_cookie, samesite="lax",
                            path="/", max_age=self.config.refresh_days * 86400)


def _role_label(person: SeedPerson) -> str:
    roles = {p.role for p in person.positions}
    if "data_admin" in roles:
        return "admin"
    return "cxo" if roles & {"cfo", "ceo"} else "employee"


def build_auth(sessions: Sessions) -> tuple[APIRouter, object]:
    """The routers and the `current_user` dependency the forwarder and the dev routes use."""

    def current_user(authorization: Annotated[str | None, Header()] = None) -> SeedPerson:
        token = (authorization or "").removeprefix("Bearer ").strip()
        person = sessions.person_for(token, "access")
        if person is None:
            raise HTTPException(401, NOT_VALID, headers={"WWW-Authenticate": "Bearer"})
        return person

    router = APIRouter()

    @router.post("/api/v1/auth/refresh", summary="Renew the session", response_description="A new token pair",
                 description="Brain's refresh: the body's refresh token, or else the `brain_refresh` cookie.")
    async def refresh(response: Response, body: Annotated[RefreshRequest | None, Body()] = None,
                      brain_refresh: Annotated[str | None, Cookie()] = None) -> TokenResponse:
        token = (body.refresh_token if body else None) or brain_refresh
        person = sessions.person_for(token, "refresh")
        if person is None:
            raise HTTPException(401, NOT_VALID)
        sessions.revoke(token)  # type: ignore[arg-type]
        pair = sessions.issue(person.id)
        sessions.set_cookie(response, pair.refresh_token)
        return pair

    @router.delete("/api/v1/auth/session", status_code=204, summary="Sign out",
                   response_description="Nothing", description="Expires the cookie. No sign-in needed.")
    async def sign_out(brain_refresh: Annotated[str | None, Cookie()] = None) -> Response:
        if brain_refresh:
            sessions.revoke(brain_refresh)
        response = Response(status_code=204)
        response.delete_cookie(COOKIE, path="/")
        return response

    @router.get("/api/v1/auth/me", summary="Who am I", response_description="The signed-in person",
                description="Brain's `UserPublic` shape, plus `title`, `positions` and `perms` (devbrain only).")
    async def me(person: Annotated[SeedPerson, Depends(current_user)]) -> dict:
        return {"id": person.id, "tenant_id": "devbrain", "email": "", "full_name": person.name,
                "role": _role_label(person), "manager_id": None, "can_create_roles": [], "title": person.title,
                "positions": [p.claim() for p in person.positions], "perms": sorted(person.perms)}

    @router.get("/brain/dev/people", summary="People to sign in as (development)",
                response_description="The seeded people", description=DEV_NOTICE)
    async def dev_people(response: Response) -> list[dict]:
        response.headers[DEV_HEADER] = DEV_NOTICE
        return [{"id": p.id, "name": p.name, "title": p.title, "initials": p.initials, "active": p.active,
                 "positions": [x.claim() for x in p.positions], "perms": sorted(p.perms)}
                for p in sessions.seed.people.values()]

    @router.post("/brain/dev/sign-in", summary="Sign in as a seeded person (development)",
                 response_description="A token pair, and the refresh cookie", description=DEV_NOTICE)
    async def dev_sign_in(body: SignInRequest, response: Response) -> TokenResponse:
        response.headers[DEV_HEADER] = DEV_NOTICE
        person = sessions.seed.people.get(body.id)
        if person is None:
            raise HTTPException(404, "No such person in devbrain's seed.")
        if not person.active:
            raise HTTPException(403, "This person's Brain access is switched off.")
        pair = sessions.issue(person.id)
        sessions.set_cookie(response, pair.refresh_token)
        return pair

    return router, current_user
