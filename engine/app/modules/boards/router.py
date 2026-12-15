"""Databoards (web/src/features/data/http/boards.ts). Every route needs the `boards` part; handing a board over is open
to an administrator too. Only the owner changes a board (`not_owner`), and what a person may not open is `not_found`.

Boards: GET /boards, /boards/{id}, /boards/deleted, /boards/places, /boards/others (admin); POST /boards,
  /boards:from-template, /boards:from-sentence (202), /boards/{id}:duplicate; PATCH, DELETE /boards/{id}; POST :restore,
  :transfer, :follow, :unfollow, :certify, :uncertify, :shape (202), :apply, :template, :export (202)
Jobs: GET /boards/designs/{job}, /boards/exports/{job}
Pages and tiles: /boards/{id}/pages..., /boards/{id}/pages/{page}/widgets..., /boards/{id}/widgets/{tile}:restore
Publishing: GET /boards/{id}/audience, /boards/{id}/copies; POST :publish, :unpublish, :default
History: GET /boards/{id}/versions; POST /boards/{id}:restore-version
Own: /boards/{id}/filter-sets..., /board-subscriptions..., PUT /boards/{id}/subscription, /weekly-brief/subscription
Templates: GET /templates; DELETE /templates/{id}; POST /templates/{id}:restore
Rows and work: GET /widgets/{w}/rows/{row}/transactions, /work-tiles, /work-tiles/{id}/data

Writes carry Idempotency-Key, and If-Match where the caller must have the present version.
"""

from typing import Literal

from fastapi import APIRouter, Depends, Query, Request

from app.db import engine
from app.modules.figures.paging import page_of
from app.platform.access import needs, part
from app.platform.actor import Actor
from app.platform.http import PageParams, idempotency_key, if_match, write

from . import design, exports, places, publish, rows, sending, service, work
from . import schemas as s

router = APIRouter(tags=["boards"])
BOARDS = needs(part("boards"))
HAND_OVER = needs(part("boards", "admin"))
ADMIN = needs(part("admin"))


def read(fn, *args):
    with engine().connect() as conn:
        return fn(conn, *args)


# -- boards: fixed paths first, then one board ------------------------------------------------------
@router.get("/boards")
def boards(page: PageParams = Depends(), actor: Actor = Depends(BOARDS)):
    return page_of(service.boards(actor), page)


@router.get("/boards/deleted")
def deleted(page: PageParams = Depends(), actor: Actor = Depends(BOARDS)):
    return page_of(service.deleted(actor), page)


@router.get("/boards/places")
def open_places(page: PageParams = Depends(), actor: Actor = Depends(BOARDS)):
    return page_of(places.open_places(actor), page)


@router.get("/boards/others")
def others(page: PageParams = Depends(), actor: Actor = Depends(ADMIN)):
    return page_of(service.others(actor), page)


@router.get("/boards/designs/{job_id}")
def design_status(job_id: str, actor: Actor = Depends(BOARDS)):
    return design.answer(actor, job_id)


@router.get("/boards/exports/{job_id}")
def export_status(job_id: str, actor: Actor = Depends(BOARDS)):
    return exports.status(actor, job_id)


@router.post("/boards", status_code=201)
def create(body: s.BoardIn, request: Request, actor: Actor = Depends(BOARDS)):
    return write(request, lambda c: service.create(c, actor, body.title, body.widgets, body.description), 201)


@router.post("/boards:from-template", status_code=201)
def from_template(body: s.FromTemplate, request: Request, actor: Actor = Depends(BOARDS)):
    return write(request, lambda c: service.create_from_template(c, actor, body.template, body.title), 201)


@router.post("/boards:from-sentence", status_code=202)
def from_sentence(body: s.FromSentence, request: Request, actor: Actor = Depends(BOARDS)):
    if not design.has_model():        # answered at once: the tiles the sentence names, by code
        return write(request, lambda c: design.by_code(c, actor, body.sentence), 201)
    return design.from_sentence(actor, body.sentence, idempotency_key(request))


@router.get("/boards/{board_id}")
def board(board_id: str, actor: Actor = Depends(BOARDS)):
    return service.board(actor, board_id)


@router.patch("/boards/{board_id}")
def update(board_id: str, body: s.BoardPatch, request: Request, actor: Actor = Depends(BOARDS)):
    version = if_match(request)
    return write(request, lambda c: service.update(c, actor, board_id, body.model_dump(), version))


@router.delete("/boards/{board_id}")
def remove(board_id: str, request: Request, actor: Actor = Depends(BOARDS)):
    version = if_match(request)
    return write(request, lambda c: service.remove(c, actor, board_id, version))


@router.post("/boards/{board_id}:restore")
def restore(board_id: str, request: Request, actor: Actor = Depends(HAND_OVER)):
    return write(request, lambda c: service.restore(c, actor, board_id))


@router.post("/boards/{board_id}:duplicate", status_code=201)
def duplicate(board_id: str, request: Request, actor: Actor = Depends(BOARDS)):
    return write(request, lambda c: service.duplicate(c, actor, board_id), 201)


@router.post("/boards/{board_id}:transfer")
def transfer(board_id: str, body: s.Transfer, request: Request, actor: Actor = Depends(HAND_OVER)):
    version = if_match(request)
    return write(request, lambda c: service.transfer(c, actor, board_id, body.to, version))


@router.post("/boards/{board_id}:follow")
def follow(board_id: str, request: Request, actor: Actor = Depends(BOARDS)):
    return write(request, lambda c: service.set_follow(c, actor, board_id, True))


@router.post("/boards/{board_id}:unfollow")
def unfollow(board_id: str, request: Request, actor: Actor = Depends(BOARDS)):
    return write(request, lambda c: service.set_follow(c, actor, board_id, False))


@router.post("/boards/{board_id}:certify")
def certify(board_id: str, request: Request, actor: Actor = Depends(BOARDS)):
    version = if_match(request)
    return write(request, lambda c: service.certify(c, actor, board_id, version))


@router.post("/boards/{board_id}:uncertify")
def uncertify(board_id: str, body: s.Reason, request: Request, actor: Actor = Depends(BOARDS)):
    version = if_match(request)
    return write(request, lambda c: service.uncertify(c, actor, board_id, version, body.reason))


@router.post("/boards/{board_id}:shape", status_code=202)
def shape(board_id: str, body: s.ShapeIn, request: Request, actor: Actor = Depends(BOARDS)):
    return design.shape(actor, board_id, body.page, body.text, idempotency_key(request))


@router.post("/boards/{board_id}:apply")
def apply_changes(board_id: str, body: s.ApplyIn, request: Request, actor: Actor = Depends(BOARDS)):
    version = if_match(request)
    changes = [c.model_dump() for c in body.changes]
    return write(request, lambda c: service.apply_changes(c, actor, board_id, body.page, changes, version))


@router.post("/boards/{board_id}:template", status_code=201)
def make_template(board_id: str, body: s.TemplateIn, request: Request, actor: Actor = Depends(BOARDS)):
    return write(request, lambda c: service.make_template(c, actor, board_id, body.title, body.question,
                                                          body.shared), 201)


@router.post("/boards/{board_id}:export", status_code=202)
def export(board_id: str, body: s.ExportIn, request: Request, actor: Actor = Depends(BOARDS)):
    return exports.export(actor, board_id, body.page, body.format, body.filters.clean(), idempotency_key(request))


# -- pages and tiles ------------------------------------------------------------------------------------
@router.post("/boards/{board_id}/pages", status_code=201)
def create_page(board_id: str, body: s.PageIn, request: Request, actor: Actor = Depends(BOARDS)):
    version = if_match(request)
    return write(request, lambda c: service.create_page(c, actor, board_id, body.name, version, body.template), 201)


@router.patch("/boards/{board_id}/pages/{page_id}")
def update_page(board_id: str, page_id: str, body: s.PagePatch, request: Request, actor: Actor = Depends(BOARDS)):
    version = if_match(request)
    patch = {"name": body.name, "filters": body.filters.clean() if body.filters else None}
    return write(request, lambda c: service.update_page(c, actor, board_id, page_id, patch, version))


@router.delete("/boards/{board_id}/pages/{page_id}")
def remove_page(board_id: str, page_id: str, request: Request, actor: Actor = Depends(BOARDS)):
    version = if_match(request)
    return write(request, lambda c: service.remove_page(c, actor, board_id, page_id, version))


@router.post("/boards/{board_id}/pages/{page_id}:move")
def move_page(board_id: str, page_id: str, body: s.Move, request: Request, actor: Actor = Depends(BOARDS)):
    version = if_match(request)
    return write(request, lambda c: service.move_page(c, actor, board_id, page_id, body.delta, version))


@router.post("/boards/{board_id}/pages/{page_id}:restore")
def restore_page(board_id: str, page_id: str, request: Request, actor: Actor = Depends(BOARDS)):
    return write(request, lambda c: service.restore_page(c, actor, board_id, page_id))


@router.post("/boards/{board_id}/pages/{page_id}/widgets", status_code=201)
def add_widget(board_id: str, page_id: str, body: s.TileIn, request: Request, actor: Actor = Depends(BOARDS)):
    filters = body.ownFilters.clean() if body.ownFilters else None
    return write(request, lambda c: service.add_widget(c, actor, board_id, page_id, body.widget, body.size,
                                                       filters), 201)


@router.patch("/boards/{board_id}/pages/{page_id}/widgets/{tile_id}")
def change_widget(board_id: str, page_id: str, tile_id: str, body: s.TilePatch, request: Request,
                  actor: Actor = Depends(BOARDS)):
    version = if_match(request)
    return write(request, lambda c: service.change_widget(c, actor, board_id, page_id, tile_id, version,
                                                          body.move, body.size))


@router.delete("/boards/{board_id}/pages/{page_id}/widgets/{tile_id}")
def remove_widget(board_id: str, page_id: str, tile_id: str, request: Request, actor: Actor = Depends(BOARDS)):
    version = if_match(request)
    return write(request, lambda c: service.remove_widget(c, actor, board_id, page_id, tile_id, version))


@router.post("/boards/{board_id}/widgets/{tile_id}:restore")
def restore_widget(board_id: str, tile_id: str, request: Request, actor: Actor = Depends(BOARDS)):
    return write(request, lambda c: service.restore_widget(c, actor, board_id, tile_id))


# -- publishing ------------------------------------------------------------------------------------------
@router.get("/boards/{board_id}/audience")
def audience(board_id: str, scope: Literal["department", "company", "group"] = Query(...),
             ref: str | None = Query(None, max_length=120), actor: Actor = Depends(BOARDS)):
    return read(publish.audience, actor, board_id, scope, ref)


@router.get("/boards/{board_id}/copies")
def copies(board_id: str, page: PageParams = Depends(), actor: Actor = Depends(BOARDS)):
    return page_of(read(publish.copies, actor, board_id), page)


@router.post("/boards/{board_id}:publish")
def publish_board(board_id: str, body: s.Place, request: Request, actor: Actor = Depends(BOARDS)):
    version = if_match(request)
    return write(request, lambda c: publish.publish(c, actor, board_id, body.scope, body.ref, version))


@router.post("/boards/{board_id}:unpublish")
def unpublish(board_id: str, request: Request, actor: Actor = Depends(BOARDS)):
    version = if_match(request)
    return write(request, lambda c: publish.unpublish(c, actor, board_id, version))


@router.post("/boards/{board_id}:default")
def set_default(board_id: str, body: s.DefaultIn, request: Request, actor: Actor = Depends(BOARDS)):
    version = if_match(request)
    return write(request, lambda c: publish.set_default(c, actor, board_id, body.on, version))


# -- history ----------------------------------------------------------------------------------------------
@router.get("/boards/{board_id}/versions")
def versions(board_id: str, page: PageParams = Depends(), actor: Actor = Depends(BOARDS)):
    return page_of(read(publish.versions, actor, board_id), page)


@router.post("/boards/{board_id}:restore-version")
def restore_version(board_id: str, body: s.VersionIn, request: Request, actor: Actor = Depends(BOARDS)):
    version = if_match(request)
    return write(request, lambda c: publish.restore_version(c, actor, board_id, body.version, version))


# -- saved filter sets ---------------------------------------------------------------------------------------
@router.get("/boards/{board_id}/filter-sets")
def filter_sets(board_id: str, page: PageParams = Depends(), actor: Actor = Depends(BOARDS)):
    return page_of(read(publish.filter_sets, actor, board_id), page)


@router.post("/boards/{board_id}/filter-sets", status_code=201)
def save_filters(board_id: str, body: s.FilterSetIn, request: Request, actor: Actor = Depends(BOARDS)):
    return write(request, lambda c: publish.save_filters(c, actor, board_id, body.name, body.filters.clean()), 201)


@router.patch("/boards/{board_id}/filter-sets/{set_id}")
def change_filters(board_id: str, set_id: str, body: s.FilterSetPatch, request: Request,
                   actor: Actor = Depends(BOARDS)):
    version = if_match(request)
    filters = body.filters.clean() if body.filters else None
    return write(request, lambda c: publish.change_filters(c, actor, board_id, set_id, body.name, filters, version))


@router.delete("/boards/{board_id}/filter-sets/{set_id}")
def remove_filters(board_id: str, set_id: str, request: Request, actor: Actor = Depends(BOARDS)):
    version = if_match(request)
    return write(request, lambda c: publish.remove_filters(c, actor, board_id, set_id, version))


@router.post("/boards/{board_id}/filter-sets/{set_id}:restore")
def restore_filters(board_id: str, set_id: str, request: Request, actor: Actor = Depends(BOARDS)):
    return write(request, lambda c: publish.restore_filters(c, actor, board_id, set_id))


# -- scheduled sending ---------------------------------------------------------------------------------------
@router.get("/board-subscriptions")
def subscriptions(page: PageParams = Depends(), actor: Actor = Depends(BOARDS)):
    return page_of(sending.subscriptions(actor), page)


@router.put("/boards/{board_id}/subscription")
def subscribe(board_id: str, body: s.SubscriptionIn, request: Request, actor: Actor = Depends(BOARDS)):
    return write(request, lambda c: sending.subscribe(c, actor, board_id, body.cadence, body.hour, body.weekday,
                                                      body.channels))


@router.put("/weekly-brief/subscription")
def subscribe_brief(body: s.SubscriptionIn, request: Request, actor: Actor = Depends(BOARDS)):
    return write(request, lambda c: sending.subscribe(c, actor, None, body.cadence, body.hour, body.weekday,
                                                      body.channels))


@router.delete("/board-subscriptions/{subscription_id}")
def unsubscribe(subscription_id: str, request: Request, actor: Actor = Depends(BOARDS)):
    version = if_match(request)
    return write(request, lambda c: sending.unsubscribe(c, actor, subscription_id, version))


@router.post("/board-subscriptions/{subscription_id}:restore")
def resubscribe(subscription_id: str, request: Request, actor: Actor = Depends(BOARDS)):
    return write(request, lambda c: sending.resubscribe(c, actor, subscription_id))


# -- templates ------------------------------------------------------------------------------------------------
@router.get("/templates")
def templates(page: PageParams = Depends(), actor: Actor = Depends(BOARDS)):
    return page_of(service.templates(actor), page)


@router.delete("/templates/{template_id}")
def remove_template(template_id: str, request: Request, actor: Actor = Depends(BOARDS)):
    version = if_match(request)
    return write(request, lambda c: service.remove_template(c, actor, template_id, version))


@router.post("/templates/{template_id}:restore")
def restore_template(template_id: str, request: Request, actor: Actor = Depends(BOARDS)):
    return write(request, lambda c: service.restore_template(c, actor, template_id))


# -- the records behind a row, and work tiles ----------------------------------------------------------------
@router.get("/widgets/{widget_id}/rows/{row:path}/transactions")
def row_transactions(widget_id: str, row: str, period: str | None = Query(None, max_length=40),
                     company: str | None = Query(None, max_length=120),
                     project: str | None = Query(None, max_length=120), actor: Actor = Depends(BOARDS)):
    return rows.behind(actor, widget_id, row, {"period": period, "company": company, "project": project})


@router.get("/work-tiles")
def work_tiles(page: PageParams = Depends(), actor: Actor = Depends(BOARDS)):
    return page_of(work.offered(actor), page)


@router.get("/work-tiles/{widget_id}/data")
def work_data(widget_id: str, actor: Actor = Depends(BOARDS)):
    return work.data(actor, widget_id)
