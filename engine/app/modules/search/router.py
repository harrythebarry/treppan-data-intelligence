"""GET /search?q=: boards, lenses, signals, rooms, cases and KPIs by name, each only where this person may open it. Open to
everybody signed in: a module whose part they do not hold answers nothing."""

from fastapi import APIRouter, Depends, Query

from app.platform.access import needs, signed_in
from app.platform.actor import Actor

from . import service

router = APIRouter(tags=["search"])


@router.get("/search")
def search(q: str = Query("", max_length=100), actor: Actor = Depends(needs(signed_in()))):
    return {"items": service.search(actor, q), "next": None}
