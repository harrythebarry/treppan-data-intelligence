"""The tracked-task routes for tests/access/test_every_route.py: one task the person owns on a figure they do not see."""

from uuid import uuid4

from sqlalchemy import text

from app.db import json_param

D = "/api/data/v1"
ROUTES = {
    ("GET", D + "/tracked-tasks"): {},
    ("GET", D + "/tracked-tasks/suggest"): {"params": {"kpi": "FREE_CASH", "slice": "Group"}, "refused": True},
    ("POST", D + "/tracked-tasks"): {"json": {"title": "Raise free cash", "kpi": "FREE_CASH", "slice": "Group", "owner": "rania",
                                             "target": 5, "due": "2099-01-01", "evidence": {"what": "It moves"}},
                                     "refused": True},
    ("GET", D + "/tracked-tasks/{tracked_id}"): {},
    ("POST", D + "/tracked-tasks/{tracked_id}:watch"): {},
}
SHOWS = [("GET", D + "/tracked-tasks"), ("GET", D + "/tracked-tasks/{tracked_id}")]


def store(conn, owner: str, planted: str, publication_id) -> dict:
    link = str(uuid4())
    conn.execute(text("""INSERT INTO di.tasks_links(id,status,task_id,task_url,title,kpi,slice,request,op,target,raised_value,
                            raised_publication_id,raised_as_of,project_id,place,owner,raiser,due,evidence,created_by)
                         SELECT :id,'linked','tsk-planted','/projects/p/tasks/t','Raise free cash','FREE_CASH','Group',
                            CAST(:r AS jsonb),'gte',:v,:v,:p,b.as_of,'prj-finops-development','Finance operations',:o,'cfo',
                            DATE '2099-01-01','{"what":"It moves"}','cfo'
                         FROM ops.publications p JOIN ops.batches b ON b.id=p.batch_id WHERE p.id=:p"""),
                 {"id": link, "r": json_param({"page": {}, "scope": "*", "period": None}), "v": int(planted), "o": owner,
                  "p": publication_id})
    conn.execute(text("""INSERT INTO di.tasks_checks(link_id,publication_id,as_of,value,verdict)
                         SELECT :id,:p,b.as_of,:v,'not_met' FROM ops.publications p JOIN ops.batches b ON b.id=p.batch_id
                         WHERE p.id=:p"""), {"id": link, "p": publication_id, "v": int(planted)})
    return {"tracked_id": "tsk-planted"}
