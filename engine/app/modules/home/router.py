"""Home: the summary, the followed figures, what needs the person and the daily bundle
(web/src/features/data/http/home.ts). Every route needs a signed-in person; figures on Home come
from the figures service, cut to the person's access."""

from fastapi import APIRouter, Depends

from app.platform.access import needs, signed_in
from app.platform.actor import Actor

from . import service

router = APIRouter(prefix="/home", tags=["home"])
SIGNED_IN = needs(signed_in())


@router.get("/summary")
def summary(actor: Actor = Depends(SIGNED_IN)):
    return service.summary(actor)


@router.get("/followed")
def followed(actor: Actor = Depends(SIGNED_IN)):
    return service.followed(actor)


@router.get("/needs-you")
def needs_you(actor: Actor = Depends(SIGNED_IN)):
    return service.needs_you(actor)


@router.get("/daily")
def daily(actor: Actor = Depends(SIGNED_IN)):
    return service.daily(actor)
