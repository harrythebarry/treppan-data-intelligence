"""Evidence Intelligence (web/src/features/data/http/evidence.ts). Everything is read as whoever asks.

    GET    /evidence/context?kpi=&slice=&counterparty=&from=&to=     what is around a figure in Brain
    GET    /evidence/tracked                                         tasks tied to a figure, with where their case stands
    GET    /cases?queue=review|all      GET /cases/{id}
    POST   /cases/{id}:rerun            POST /cases/{id}:decide
    POST   /claims                      DELETE /claims/{id}          POST /claims/{id}:restore
    GET    /meetings/{id}/claims        POST /meetings/{id}/claims:check
    GET    /tasks                       GET /tasks/{id}              POST /tasks/{id}:check    POST /tasks/{id}:override
    GET PUT DELETE /tasks/{id}/evidence-description    POST ...:restore    GET ...:draft
    GET POST /playbooks                 PATCH /playbooks/{id}        POST /playbooks/{id}:retire | :restore
    POST   /evidence-packs              GET /evidence-packs/{id}     GET /evidence-packs/{id}/download
"""

from __future__ import annotations

from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import FileResponse

from app.platform.access import needs, part, signed_in
from app.platform.actor import Actor
from app.platform.errors import DataError
from app.platform.http import PageParams, idempotency_key, if_match, paged, write

from . import cases, claims, context, descriptions, meetings, packs, pages, playbooks, service
from .schemas import ClaimIn, DecisionIn, DescriptionIn, PackIn, PlaybookIn, PlaybookPatch, ReasonIn

router = APIRouter(tags=["evidence"])
SIGNED_IN = needs(signed_in())      # what opens is decided per case, task and figure
EVIDENCE = needs(part("evidence"))
PLAYBOOKS = needs(part("playbooks"))


def version_sent(request: Request) -> int | None:
    return if_match(request) if request.headers.get("if-match") else None


# -- around a figure -----------------------------------------------------------------------------------------
@router.get("/evidence/context")
def figure_context(kpi: str, slice: str | None = None, counterparty: str | None = Query(None, max_length=120),
                   start: date | None = Query(None, alias="from"), end: date | None = Query(None, alias="to"),
                   actor: Actor = Depends(SIGNED_IN)):
    if (start is None) != (end is None) or (start and start > end):
        raise DataError("invalid", "Give both dates, the first before the last.")
    return context.for_figure(actor, kpi, slice, counterparty, (start, end) if start else None)


@router.get("/evidence/tracked")
def tracked(actor: Actor = Depends(SIGNED_IN)):
    return {"items": pages.tracked(actor), "next": None}


# -- cases ------------------------------------------------------------------------------------------------------
@router.get("/cases")
def list_cases(queue: Literal["review", "all"] = "review", page: PageParams = Depends(), actor: Actor = Depends(SIGNED_IN)):
    rows = cases.listed(actor, queue, page.after, page.limit + 1)
    return paged(rows, page.limit, lambda r: (r["created_at"].isoformat(), r["id"]),
                 lambda r: cases.present(actor, r, full=False))


@router.get("/cases/{case_id}")
def get_case(case_id: str, actor: Actor = Depends(SIGNED_IN)):
    return service.case(actor, case_id)


@router.post("/cases/{case_id}:rerun")
def rerun(case_id: str, request: Request, actor: Actor = Depends(SIGNED_IN)):
    answer = write(request, lambda conn: service.rerun(conn, actor, case_id))
    claims.queue(case_id)
    return answer


@router.post("/cases/{case_id}:decide")
def decide(case_id: str, body: DecisionIn, request: Request, actor: Actor = Depends(SIGNED_IN)):
    return write(request, lambda conn: service.decide(conn, actor, case_id, body.what, body.reason))


@router.post("/claims", status_code=201)
def claim(body: ClaimIn, request: Request, actor: Actor = Depends(EVIDENCE)):
    opened: list[str] = []

    def work(conn):
        made = service.claim(conn, actor, body.model_dump())
        opened.append(made["id"])
        return made

    answer = write(request, work, status=201)
    for case_id in opened:
        claims.queue(case_id)
    return answer


@router.delete("/claims/{claim_id}")
def withdraw(claim_id: str, request: Request, actor: Actor = Depends(EVIDENCE)):
    return write(request, lambda conn: claims.withdraw(conn, actor, claim_id, version_sent(request)))


@router.post("/claims/{claim_id}:restore")
def restore_claim(claim_id: str, request: Request, actor: Actor = Depends(EVIDENCE)):
    def work(conn):
        claims.restore(conn, actor, claim_id)
        return cases.case_in(conn, actor, claim_id)
    return write(request, work)


# -- meetings -----------------------------------------------------------------------------------------------------
@router.get("/meetings/{meeting_id}/claims")
def meeting_claims(meeting_id: str, actor: Actor = Depends(EVIDENCE)):
    return meetings.listed(actor, meeting_id)


@router.post("/meetings/{meeting_id}/claims:check", status_code=202)
def check_meeting(meeting_id: str, request: Request, actor: Actor = Depends(EVIDENCE)):
    if actor.previewing:
        raise DataError("forbidden", "Nothing can be changed while previewing a role.")
    meetings.ask(actor, meeting_id, idempotency_key(request))
    return meetings.listed(actor, meeting_id)


# -- tasks ----------------------------------------------------------------------------------------------------------
@router.get("/tasks")
def list_tasks(actor: Actor = Depends(SIGNED_IN)):
    return {"items": pages.listed(actor), "next": None}


@router.get("/tasks/{ref}")
def task(ref: str, actor: Actor = Depends(SIGNED_IN)):
    return pages.page(actor, ref)


@router.post("/tasks/{ref}:check")
def check_task(ref: str, request: Request, actor: Actor = Depends(SIGNED_IN)):
    return write(request, lambda conn: service.check_task(conn, actor, ref))


@router.post("/tasks/{ref}:override")
def override(ref: str, body: ReasonIn, request: Request, actor: Actor = Depends(SIGNED_IN)):
    return write(request, lambda conn: service.ask_override(conn, actor, ref, body.reason))


@router.get("/tasks/{ref}/evidence-description")
def description(ref: str, actor: Actor = Depends(SIGNED_IN)):
    return service.description(actor, ref)


@router.get("/tasks/{ref}/evidence-description:draft")
def draft(ref: str, source: Literal["meeting", "manual"] = "manual", actor: Actor = Depends(SIGNED_IN)):
    return service.draft(actor, ref, source)


@router.put("/tasks/{ref}/evidence-description")
def describe(ref: str, body: DescriptionIn, request: Request, actor: Actor = Depends(SIGNED_IN)):
    t = service.described(actor, ref)
    return write(request, lambda conn: descriptions.save(conn, actor, t, body.model_dump(), version_sent(request)))


@router.delete("/tasks/{ref}/evidence-description")
def undescribe(ref: str, request: Request, actor: Actor = Depends(SIGNED_IN)):
    t = service.described(actor, ref)
    return write(request, lambda conn: descriptions.remove(conn, actor, t, if_match(request)))


@router.post("/tasks/{ref}/evidence-description:restore")
def restore_description(ref: str, request: Request, actor: Actor = Depends(SIGNED_IN)):
    t = service.described(actor, ref)
    return write(request, lambda conn: descriptions.restore(conn, actor, t))


# -- playbooks -------------------------------------------------------------------------------------------------------
@router.get("/playbooks")
def list_playbooks(retired: bool = False, actor: Actor = Depends(SIGNED_IN)):
    return {"items": playbooks.listed(retired), "next": None}


@router.post("/playbooks", status_code=201)
def create_playbook(body: PlaybookIn, request: Request, actor: Actor = Depends(PLAYBOOKS)):
    return write(request, lambda conn: playbooks.create(conn, actor, body.model_dump()), status=201)


@router.patch("/playbooks/{playbook_id}")
def update_playbook(playbook_id: str, body: PlaybookPatch, request: Request, actor: Actor = Depends(PLAYBOOKS)):
    changed = {k: v for k, v in body.model_dump(exclude_unset=True).items() if v is not None}
    return write(request, lambda conn: playbooks.update(conn, playbook_id, changed, if_match(request)))


@router.post("/playbooks/{playbook_id}:retire")
def retire_playbook(playbook_id: str, request: Request, actor: Actor = Depends(PLAYBOOKS)):
    return write(request, lambda conn: playbooks.retire(conn, actor, playbook_id, if_match(request)))


@router.post("/playbooks/{playbook_id}:restore")
def restore_playbook(playbook_id: str, request: Request, actor: Actor = Depends(PLAYBOOKS)):
    return write(request, lambda conn: playbooks.restore(conn, playbook_id))


# -- packs ---------------------------------------------------------------------------------------------------------------
@router.post("/evidence-packs", status_code=202)
def ask_pack(body: PackIn, request: Request, actor: Actor = Depends(SIGNED_IN)):
    asked: list[str] = []

    def work(conn):
        made = packs.create(conn, actor, body.model_dump())
        asked.append(made["id"])
        return made

    answer = write(request, work, status=202)
    for pack_id in asked:
        packs.queue(pack_id)
    return answer


@router.get("/evidence-packs/{pack_id}")
def pack(pack_id: str, actor: Actor = Depends(SIGNED_IN)):
    return packs.pack(actor, pack_id)


@router.get("/evidence-packs/{pack_id}/download")
def download_pack(pack_id: str, actor: Actor = Depends(SIGNED_IN)):
    path, name = packs.file(actor, pack_id)
    return FileResponse(path, media_type="application/pdf", filename=name)
