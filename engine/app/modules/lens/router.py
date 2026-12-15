"""Data Lens (web/src/features/data/http/lens.ts). Importing this module plugs in what runs on the worker (`follow`).

    /lenses, /signals                     part "lens" (receive signals); changing a lens: the manage right or its maker
    /me/lens-subscriptions                part "lens" to subscribe; the list is mine
    /me/alerts, /me/watches               signed in; each is its owner's alone
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request, Response

from app.modules.home import service as home
from app.platform.access import needs, owner, part, signed_in
from app.platform.actor import Actor
from app.platform.http import if_match, write

from . import alerts, board, service, signals, watches
from . import follow as follow  # registers the job and the clock
from .schemas import (
    AlertCreate,
    AlertPatch,
    Dismiss,
    LensCreate,
    LensPatch,
    Snooze,
    Subscription,
    WatchCreate,
    WatchPatch,
)

router = APIRouter(tags=["lens"])
LENS, SIGNED_IN = needs(part("lens")), needs(signed_in())
ALERT, WATCH = needs(owner("alert")), needs(owner("watch"))


def page(items: list) -> dict:
    return {"items": items, "next": None}


# -- lenses -------------------------------------------------------------------------------------
@router.get("/lenses")
def lenses(actor: Actor = Depends(LENS)):
    return page(service.lenses(actor))


@router.post("/lenses", status_code=201)
def create_lens(body: LensCreate, request: Request, actor: Actor = Depends(LENS)):
    return write(request, lambda conn: service.create(conn, actor, body.model_dump()), status=201)


@router.get("/lenses/{lens_id}")
def lens(lens_id: str, actor: Actor = Depends(LENS)):
    return service.lens(actor, lens_id)


@router.patch("/lenses/{lens_id}")
def update_lens(lens_id: str, body: LensPatch, request: Request, actor: Actor = Depends(LENS)):
    version = if_match(request)
    return write(request, lambda conn: service.update(conn, actor, lens_id, body.model_dump(exclude_unset=True), version))


@router.delete("/lenses/{lens_id}")
def remove_lens(lens_id: str, request: Request, actor: Actor = Depends(LENS)):
    version = if_match(request)
    return write(request, lambda conn: service.remove(conn, actor, lens_id, version))


@router.post("/lenses/{lens_id}:pause")
def pause_lens(lens_id: str, request: Request, actor: Actor = Depends(LENS)):
    version = if_match(request)
    return write(request, lambda conn: service.step(conn, actor, lens_id, version, "paused"))


@router.post("/lenses/{lens_id}:resume")
def resume_lens(lens_id: str, request: Request, actor: Actor = Depends(LENS)):
    version = if_match(request)
    return write(request, lambda conn: service.step(conn, actor, lens_id, version, "resumed"))


@router.post("/lenses/{lens_id}:approve")
def approve_lens(lens_id: str, request: Request, actor: Actor = Depends(needs(part("lensManage")))):
    version = if_match(request)
    return write(request, lambda conn: service.step(conn, actor, lens_id, version, "approved"))


@router.post("/lenses/{lens_id}:reject")
def reject_lens(lens_id: str, request: Request, actor: Actor = Depends(needs(part("lensManage")))):
    version = if_match(request)
    return write(request, lambda conn: service.remove(conn, actor, lens_id, version, rejected=True))


@router.post("/lenses/{lens_id}:restore")
def restore_lens(lens_id: str, request: Request, actor: Actor = Depends(LENS)):
    return write(request, lambda conn: service.restore(conn, actor, lens_id))


# -- signals --------------------------------------------------------------------------------------
@router.get("/signals")
def list_signals(state: str | None = None, lens: str | None = None, mine: bool = False, actor: Actor = Depends(LENS)):
    return page(signals.present(signals.find(actor, state, lens, mine), actor))


@router.get("/signals/monday")
def monday(actor: Actor = Depends(LENS)):
    return board.monday(actor)


@router.get("/signals/{signal_id}")
def signal(signal_id: str, actor: Actor = Depends(LENS)):
    from app.db import engine

    with engine().connect() as conn:
        return signals.present([signals.fetch(conn, actor, signal_id)], actor, conn)[0]


@router.post("/signals/{signal_id}:acknowledge")
def acknowledge(signal_id: str, request: Request, actor: Actor = Depends(LENS)):
    return write(request, lambda conn: signals.move(conn, actor, signal_id, "acknowledge"))


@router.post("/signals/{signal_id}:dismiss")
def dismiss(signal_id: str, body: Dismiss, request: Request, actor: Actor = Depends(LENS)):
    return write(request, lambda conn: signals.move(conn, actor, signal_id, "dismiss", reason=body.reason))


@router.post("/signals/{signal_id}:snooze")
def snooze(signal_id: str, body: Snooze, request: Request, actor: Actor = Depends(LENS)):
    until = body.until if body.until.tzinfo else body.until.replace(tzinfo=signals.UTC)
    return write(request, lambda conn: signals.move(conn, actor, signal_id, "snooze", until=until))


@router.post("/signals/{signal_id}:reopen")
def reopen(signal_id: str, request: Request, actor: Actor = Depends(LENS)):
    return write(request, lambda conn: signals.move(conn, actor, signal_id, "reopen"))


# -- my subscriptions ----------------------------------------------------------------------------
@router.get("/me/lens-subscriptions")
def subscriptions(actor: Actor = Depends(SIGNED_IN)):
    return page(service.subscriptions(actor))


@router.post("/me/lens-subscriptions", status_code=201)
def subscribe(body: Subscription, request: Request, actor: Actor = Depends(LENS)):
    return write(request, lambda conn: service.subscribe(conn, actor, body.lens, body.widget), status=201)


@router.delete("/me/lens-subscriptions/{lens_id}/{widget}", status_code=204)
def unsubscribe(lens_id: str, widget: str, request: Request, actor: Actor = Depends(SIGNED_IN)):
    write(request, lambda conn: service.unsubscribe(conn, actor, lens_id, widget))
    return Response(status_code=204)


# -- my alerts -------------------------------------------------------------------------------------
@router.get("/me/alerts")
def my_alerts(actor: Actor = Depends(SIGNED_IN)):
    return page(alerts.alerts(actor))


@router.get("/me/alerts/recipients")
def recipients(widget: str, slice: str = "Group", actor: Actor = Depends(SIGNED_IN)):
    return alerts.recipients(actor, widget, slice)


@router.post("/me/alerts", status_code=201)
def create_alert(body: AlertCreate, request: Request, actor: Actor = Depends(SIGNED_IN)):
    return write(request, lambda conn: alerts.create(conn, actor, body.model_dump()), status=201)


@router.patch("/me/alerts/{alert_id}")
def update_alert(alert_id: str, body: AlertPatch, request: Request, actor: Actor = Depends(ALERT)):
    version = if_match(request)
    return write(request, lambda conn: alerts.update(conn, actor, alert_id, body.model_dump(exclude_unset=True), version))


@router.delete("/me/alerts/{alert_id}")
def remove_alert(alert_id: str, request: Request, actor: Actor = Depends(ALERT)):
    version = if_match(request)
    return write(request, lambda conn: alerts.remove(conn, actor, alert_id, version))


@router.post("/me/alerts/{alert_id}:restore")
def restore_alert(alert_id: str, request: Request, actor: Actor = Depends(ALERT)):
    return write(request, lambda conn: alerts.restore(conn, actor, alert_id))


# -- my watches -------------------------------------------------------------------------------------
@router.get("/me/watches")
def my_watches(actor: Actor = Depends(SIGNED_IN)):
    return page(watches.watches(actor))


@router.post("/me/watches", status_code=201)
def create_watch(body: WatchCreate, request: Request, actor: Actor = Depends(SIGNED_IN)):
    return write(request, lambda conn: watches.create(conn, actor, body.model_dump()), status=201)


@router.patch("/me/watches/{watch_id}")
def update_watch(watch_id: str, body: WatchPatch, request: Request, actor: Actor = Depends(WATCH)):
    version = if_match(request)
    return write(request, lambda conn: watches.update(conn, actor, watch_id, body.model_dump(exclude_unset=True), version))


@router.delete("/me/watches/{watch_id}")
def remove_watch(watch_id: str, request: Request, actor: Actor = Depends(WATCH)):
    version = if_match(request)
    return write(request, lambda conn: watches.remove(conn, actor, watch_id, version))


@router.post("/me/watches/{watch_id}:restore")
def restore_watch(watch_id: str, request: Request, actor: Actor = Depends(WATCH)):
    return write(request, lambda conn: watches.restore(conn, actor, watch_id))


home.register_module("lens", board.card)
home.register_needs("lens", board.needs)
home.register_daily("lens", board.daily)
home.register_counts("lens", board.counts)
