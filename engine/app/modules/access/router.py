"""Access: who the caller is, the "Preview as" personas, people, and (for `admin`) roles against
domains, presets, grant changes with a reason, effective access, who can see a domain, and the
mappings of Brain's organisation to the data (web/src/features/data/http/access.ts).

`me`, `personas` and `people` need a signed-in person; everything else needs the `admin` part
(`data.access:manage`). Writes need an Idempotency-Key and a reason, and are audited.
"""

from fastapi import APIRouter, Depends, Request

from app.modules.figures.paging import page_of
from app.platform.access import needs, part, signed_in
from app.platform.actor import Actor
from app.platform.http import PageParams, if_match, write

from . import service
from .schemas import GrantChangeIn, MappingIn, RoleCreateIn

router = APIRouter(prefix="/access", tags=["access"])
SIGNED_IN = needs(signed_in())
ADMIN = needs(part("admin"))


@router.get("/me")
def me(actor: Actor = Depends(SIGNED_IN)):
    return service.me(actor)


@router.get("/personas")
def personas(actor: Actor = Depends(SIGNED_IN)):
    return service.personas()


@router.get("/people")
def people(page: PageParams = Depends(), actor: Actor = Depends(SIGNED_IN)):
    return page_of(service.people(), page)


@router.get("/people/{person_id}/effective")
def effective(person_id: str, actor: Actor = Depends(ADMIN)):
    return service.effective(person_id)


@router.get("/roles")
def roles(page: PageParams = Depends(), actor: Actor = Depends(ADMIN)):
    return page_of(service.list_roles(), page)


@router.post("/roles", status_code=201)
def create_role(body: RoleCreateIn, request: Request, actor: Actor = Depends(ADMIN)):
    return write(request, lambda conn: service.create_role(conn, actor, body.model_dump()),
                 status=201)


@router.get("/presets")
def presets(actor: Actor = Depends(ADMIN)):
    return service.list_presets()


@router.patch("/roles/{role_id}/grants")
def update_grants(role_id: str, body: GrantChangeIn, request: Request,
                  actor: Actor = Depends(ADMIN)):
    change = body.model_dump(exclude={"reason"}, exclude_none=True)
    # The app's contract sends no version here; a caller that has one sends If-Match.
    version = if_match(request) if "if-match" in request.headers else None
    return write(request, lambda conn: service.update_grants(conn, actor, role_id, change,
                                                             body.reason, version))


@router.get("/domains/{domain}/who")
def who_can_see(domain: str, actor: Actor = Depends(ADMIN)):
    return service.who_can_see(domain)


@router.get("/mappings")
def mappings(page: PageParams = Depends(), actor: Actor = Depends(ADMIN)):
    return page_of(service.list_mappings(), page)


@router.put("/mappings/{kind}/{brain_id}")
def set_mapping(kind: str, brain_id: str, body: MappingIn, request: Request,
                actor: Actor = Depends(ADMIN)):
    return write(request, lambda conn: {"items": service.set_mapping(
        conn, actor, kind, brain_id, body.model_dump())})
