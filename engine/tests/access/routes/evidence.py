"""The Evidence routes for tests/access/test_every_route.py: a case, a claim, a description and a pack on a figure the person
does not see. The case's subject is a tracked task of theirs, so the Tracked level is tried as well."""

from uuid import uuid4

from sqlalchemy import text

from app.db import json_param

D = "/api/data/v1"
KPI = "FREE_CASH"
CASE, CLAIM = {"path": {"case_id": "case-planted"}}, {"path": {"claim_id": "case-claim"}}
TASK = {"path": {"ref": "tsk-evidence"}}
ROUTES = {
    ("GET", D + "/evidence/context"): {"params": {"kpi": KPI}, "refused": True},
    ("GET", D + "/evidence/tracked"): {},
    ("GET", D + "/cases"): {"params": {"queue": "all"}},
    ("GET", D + "/cases/{case_id}"): CASE,
    ("POST", D + "/cases/{case_id}:rerun"): "needs Brain; answers the case cut as GET /cases/{case_id} (tests/evidence/test_cases.py)",
    ("POST", D + "/cases/{case_id}:decide"): {**CASE, "json": {"what": "more"}},
    ("POST", D + "/claims"): {"json": {"text": "Free cash is above 1 AED", "where": "", "kpi": KPI}, "refused": True},
    ("DELETE", D + "/claims/{claim_id}"): CLAIM,
    ("POST", D + "/claims/{claim_id}:restore"): {**CLAIM, "refused": True},
    ("GET", D + "/meetings/{meeting_id}/claims"): "needs Brain; cut by what each verdict rests on (tests/evidence/test_meetings.py)",
    ("POST", D + "/meetings/{meeting_id}/claims:check"): "needs Brain; answers as the GET",
    ("GET", D + "/tasks"): {},
    ("GET", D + "/tasks/{ref}"): TASK,
    ("POST", D + "/tasks/{ref}:check"): "needs Brain; answers two ids",
    ("POST", D + "/tasks/{ref}:override"): {**TASK, "json": {"reason": "As agreed"}},
    ("GET", D + "/tasks/{ref}/evidence-description"): TASK,
    ("GET", D + "/tasks/{ref}/evidence-description:draft"): TASK,
    ("PUT", D + "/tasks/{ref}/evidence-description"): "words without a figure: one that holds a digit is refused",
    ("DELETE", D + "/tasks/{ref}/evidence-description"): "a type, an id and a date",
    ("POST", D + "/tasks/{ref}/evidence-description:restore"): {**TASK, "refused": True},
    ("GET", D + "/playbooks"): {},
    ("POST", D + "/playbooks"): "a kind of task and where to look; a figure in it is refused",
    ("PATCH", D + "/playbooks/{playbook_id}"): "a kind of task and where to look",
    ("POST", D + "/playbooks/{playbook_id}:retire"): "a kind of task and where to look",
    ("POST", D + "/playbooks/{playbook_id}:restore"): "a kind of task and where to look",
    ("POST", D + "/evidence-packs"): {"json": {"type": "figure", "kpi": KPI}, "refused": True},
    ("GET", D + "/evidence-packs/{pack_id}"): {},
    ("GET", D + "/evidence-packs/{pack_id}/download"): {"refused": True},
}
SHOWS = [("GET", D + "/cases"), ("GET", D + "/cases/{case_id}"), ("GET", D + "/tasks/{ref}"), ("GET", D + "/evidence/tracked")]


def store(conn, owner: str, planted: str, publication_id) -> dict:
    link, pack = str(uuid4()), str(uuid4())
    said = f"Free cash, Group: AED {planted}, target at least AED {planted}"
    check = json_param([{"about": "figure", "verdict": "contradicted", "text": said, "figure": True}])
    found = json_param([{"kind": "figure", "title": said, "where": "The load", "figure": True, "side": "against"}])
    conn.execute(text("""INSERT INTO di.tasks_links(id,status,task_id,task_url,title,kpi,slice,request,op,target,raised_value,
                            raised_publication_id,raised_as_of,project_id,place,owner,raiser,due,evidence,brain_status,created_by)
                         SELECT :id,'linked','tsk-evidence','/projects/p/tasks/e','Lift free cash','FREE_CASH','Group',
                            CAST(:r AS jsonb),'gte',:v,:v,:p,b.as_of,'prj-finops-development','Finance operations','cfo',:o,
                            DATE '2099-01-01','{"what":"It moves"}','done','cfo'
                         FROM ops.publications p JOIN ops.batches b ON b.id=p.batch_id WHERE p.id=:p"""),
                 {"id": link, "r": json_param({"page": {}, "scope": "*", "period": None}), "v": int(planted), "o": owner,
                  "p": publication_id})
    for id_, kind, task, statement in (("case-planted", "task_done", "tsk-evidence", None),
                                       ("case-claim", "claim", None, f"Free cash is AED {planted}")):
        conn.execute(text("""INSERT INTO di.evidence_cases(id,kind,task_id,name,kpi,slice,verdict,reviewer,claimant,
                                publication_id,checked_at,created_by)
                             VALUES(:i,:k,:t,'Lift free cash','FREE_CASH','Group','contradicted',:o,:o,:p,now(),'cfo')"""),
                     {"i": id_, "k": kind, "t": task, "o": owner, "p": publication_id})
        conn.execute(text("""INSERT INTO di.evidence_checks(case_id,statement,summary,checks,artifacts,explanation,
                                computed_scope,computed_reads)
                             VALUES(:i,:st,:s,CAST(:c AS jsonb),CAST(:a AS jsonb),:e,'*','{"cash":"*"}')"""),
                     {"i": id_, "st": statement, "s": "It has not reached the target.", "c": check, "a": found, "e": said})
    conn.execute(text("""INSERT INTO di.evidence_packs(id,person,about,status,relative_path,computed_scope,computed_reads)
                         VALUES(:i,:o,'{"type":"case","id":"case-planted"}','ready','x/report.pdf','*','{"cash":"*"}')"""),
                 {"i": pack, "o": owner})
    return {"pack_id": pack}
