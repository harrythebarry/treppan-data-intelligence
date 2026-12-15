"""No route of either API gives a figure to somebody whose level is `none` in every domain.

Every route is listed here. One that can answer with figures is called, as that person, on objects
that hold figures and belong to them; the answer must hold none. One that cannot is listed with the
reason. A new route with no line fails `test_every_route_is_listed`.

A figure is any number of 1,000 or more, sent as a number or as text, under a key that is not in
NOT_FIGURES, or any planted figure anywhere in the answer. Counts and settings are named there."""

import json
import re
from uuid import uuid4

import pytest
from sqlalchemy import text

from app.db import engine, json_param
from tests.access.conftest import as_brain
from tests.access.routes import MODULES

D, V = "/api/data/v1", "/api/v1"
ME = "yousef"
# Group-wide rows, no level in any domain, and every part a route may ask for.
NOBODY = [{"role": "data_admin", "at": "group", "ref": None}]
PARTS = {"boards", "publish", "lens", "lensManage", "rooms", "evidence", "playbooks", "admin",
         "certify", "sources"}
PLANTED = "87654321"                       # in every stored object below
# Settings, counts and sizes: keys whose large numbers are not figures of the ledger.
NOT_FIGURES = {"materiality_aed", "quality", "position", "revision", "duration_ms", "checks",
               "periods"}
TILE = {"kind": "tile", "element": {"measure": "FREE_CASH"}}
CHART = {"kind": "bar", "measures": ["AR_OPEN"], "group_by": ["business"]}
CLAIM = {"plan": {"claim": "Free cash is above one", "testable": True, "assertions": [
    {"kind": "level", "measure": "FREE_CASH", "operator": "gt", "threshold": 1,
     "text": "Free cash is above one"}]}}

# (method, path): the call to make, with {names} from `stored`, or a reason it has no figure.
ROUTES = {
    ("GET", D + "/figures"): {"params": {"kpi": "FREE_CASH"}},
    ("GET", D + "/figures/transactions"): {"params": {"kpi": "AR_OPEN"}},
    ("GET", D + "/evidence/figure"): {"params": {"kpi": "AR_OPEN"}},
    ("GET", D + "/kpis"): {},
    ("GET", D + "/kpis/{kpi_id}"): {"path": {"kpi_id": "FREE_CASH"}},
    ("GET", D + "/widgets"): {},
    ("GET", D + "/widgets/{widget_id}"): {"path": {"widget_id": "w-free-cash"}},
    ("GET", D + "/widgets/{widget_id}/data"): {"path": {"widget_id": "w-free-cash"}},
    ("POST", D + "/widgets/{widget_id}:export"): {"path": {"widget_id": "w-free-cash"},
                                                  "json": {}},
    ("GET", D + "/home/daily"): {},
    ("GET", D + "/home/followed"): {},
    ("GET", D + "/home/needs-you"): {},
    ("GET", D + "/home/summary"): {},
    ("GET", D + "/access/me"): {},
    ("GET", D + "/dimensions"): {},
    ("GET", D + "/access/people/{person_id}/effective"): {"path": {"person_id": "yousef"}},
    ("GET", D + "/access/domains/{domain}/who"): "role names and levels",
    ("GET", D + "/access/mappings"): "Brain ids and business names",
    ("PUT", D + "/access/mappings/{kind}/{brain_id}"): "Brain ids and business names",
    ("GET", D + "/access/people"): "names",
    ("GET", D + "/access/personas"): "names",
    ("GET", D + "/access/presets"): "role names and levels",
    ("GET", D + "/access/roles"): "role names and levels",
    ("POST", D + "/access/roles"): "role names and levels",
    ("PATCH", D + "/access/roles/{role_id}/grants"): "role names and levels",

    ("POST", V + "/metrics/query"): {"json": {"request": {"measures": ["FREE_CASH"]}}},
    ("POST", V + "/drill"): {"json": {"measure": "AR_OPEN", "breakdown": "business"}},
    ("POST", V + "/drill/export"): {"json": {"measure": "AR_OPEN"}},
    ("POST", V + "/elements/render"): {"json": TILE},
    ("POST", V + "/charts/drill"): {"json": {"chart": CHART, "value": "Development",
                                             "to": "project"}},
    ("POST", V + "/claims/recheck"): {"json": CLAIM},
    ("GET", V + "/dashboards/standard/{template_id}"): {"path": {"template_id": "overview"}},
    ("POST", V + "/dashboards/standard/{template_id}/exports"): {
        "path": {"template_id": "overview"}, "json": {"format": "xlsx"}, "refused": True},
    ("GET", V + "/dashboards/{dashboard_id}"): {},
    ("GET", V + "/dashboards/{dashboard_id}/render"): {},
    ("GET", V + "/dashboards/{dashboard_id}/revisions"): {},
    ("POST", V + "/dashboards/{dashboard_id}/exports"): {"json": {"format": "xlsx"},
                                                         "refused": True},
    ("GET", V + "/dashboards"): {},
    ("GET", V + "/dashboards/library"): {},
    ("GET", V + "/pins"): {},
    ("POST", V + "/pins"): {"json": {"title": "x", **TILE}, "refused": True},
    ("GET", V + "/alerts"): {},
    ("GET", V + "/tasks"): {},
    ("GET", V + "/tasks/{task_id}"): {},
    ("POST", V + "/tasks"): {"json": {"title": "x", "measure": "FREE_CASH", "target_op": "gte",
                                      "target_value": 1, "owner_id": "cfo"}, "refused": True},
    ("POST", V + "/tasks/suggest"): {"json": {"measure": "FREE_CASH"}, "refused": True},
    ("GET", V + "/rooms"): {},
    ("GET", V + "/rooms/{room_id}"): {},
    ("GET", V + "/rooms/{room_id}/messages"): {},
    ("POST", V + "/rooms"): {"json": {"title": "x", **TILE}, "refused": True},
    ("GET", V + "/lenses"): {},
    ("GET", V + "/lenses/{lens_id}"): {"path": {"lens_id": "liquidity_runway"}},
    ("POST", V + "/lenses/{lens_id}/run"): {"path": {"lens_id": "liquidity_runway"},
                                            "refused": True},
    ("GET", V + "/findings"): {},
    ("GET", V + "/findings/{finding_id}"): {"refused": True},
    ("POST", V + "/findings/{finding_id}/acknowledge"): {"refused": True},
    ("POST", V + "/findings/{finding_id}/dismiss"): {"json": {"reason": "expected"},
                                                     "refused": True},
    ("POST", V + "/findings/{finding_id}/task"): {"json": {"owner_id": "cfo"}, "refused": True},
    ("GET", V + "/queries/{query_id}"): {"refused": True},
    ("GET", V + "/messages/{message_id}"): {"refused": True},
    ("GET", V + "/conversations/{conversation_id}"): {},
    ("GET", V + "/conversations"): {},
    ("GET", V + "/jobs/{job_id}"): {},
    ("GET", V + "/jobs/{job_id}/events"): {},
    ("GET", V + "/briefs/today"): {"refused": True},
    ("POST", V + "/briefs/{brief_id}/exports"): {"json": {"format": "pdf"}, "refused": True},
    ("GET", V + "/reports"): {},
    ("GET", V + "/reports/{report_id}"): {},
    ("GET", V + "/reports/{report_id}/revisions"): {},
    ("GET", V + "/reports/{report_id}/revisions/{revision_id}"): {"refused": True},
    ("POST", V + "/reports/{report_id}/exports"): {"json": {"format": "xlsx"}, "refused": True},
    ("GET", V + "/exports"): {},
    ("GET", V + "/exports/{export_id}/download"): {"refused": True},
    ("GET", V + "/controls"): {},
    ("GET", V + "/watch"): {},
    ("GET", V + "/catalog"): {},
    ("GET", V + "/context"): {},
    ("GET", V + "/data/status"): {},
    ("GET", V + "/loads"): {},
    ("GET", V + "/filters"): {},
    ("GET", V + "/filters/values"): {"params": {"dimension": "customer"}},

    ("POST", V + "/briefs/daily"): "queues a job; its result is read at /jobs and /briefs/today",
    ("POST", V + "/insights"): "queues a job; its result is read at /jobs",
    ("POST", V + "/reports"): "queues a job; its result is read at /jobs and /reports",
    ("POST", V + "/reports/{report_id}/revisions"): "queues a job",
    ("POST", V + "/dashboards"): "queues a job; its result is read at /jobs and /dashboards",
    ("POST", V + "/dashboards/{dashboard_id}/revisions"): "queues a job",
    ("POST", V + "/conversations/{conversation_id}/messages"): "queues a job",
    ("POST", V + "/jobs/{job_id}/retry"): "a job's state",
    ("POST", V + "/dashboards/from-template"): "ids",
    ("POST", V + "/dashboards/{dashboard_id}/edits"): "ids",
    ("PATCH", V + "/dashboards/{dashboard_id}"): "ids",
    ("DELETE", V + "/dashboards/{dashboard_id}"): "nothing",
    ("GET", V + "/dashboards/templates"): "titles",
    ("PATCH", V + "/pins/{pin_id}"): "ids",
    ("DELETE", V + "/pins/{pin_id}"): "nothing",
    ("PATCH", V + "/tasks/{task_id}"): "ids",
    ("POST", V + "/rooms/{room_id}/members"): "ids",
    ("POST", V + "/rooms/{room_id}/messages"): "ids",
    ("POST", V + "/rooms/{room_id}/side-conversation"): "ids",
    ("POST", V + "/conversations"): "ids",
    ("DELETE", V + "/conversations/{conversation_id}"): "nothing",
    ("POST", V + "/loads/{publication_id}/activate"): "the load; see test_levels_and_rows",
    ("POST", V + "/watch/{item_id}/explain"): "ids",
    ("GET", V + "/report-templates"): "titles",
    ("GET", V + "/me"): "names",
    ("GET", V + "/profile"): "names",
    ("GET", V + "/health/live"): "state",
    ("GET", V + "/health/ready"): "state",
    ("GET", V + "/integrations/connectors"): "connector settings",
    ("GET", V + "/integrations/connections"): "connection settings",
    ("POST", V + "/integrations/connections"): "connection settings",
    ("GET", V + "/integrations/connections/{connection_id}"): "connection settings",
    ("PATCH", V + "/integrations/connections/{connection_id}"): "connection settings",
    ("DELETE", V + "/integrations/connections/{connection_id}"): "nothing",
    ("POST", V + "/integrations/connections/{connection_id}/sync"): "queues a job",
    ("POST", V + "/integrations/connections/{connection_id}/test"): "connection state",
}
# A module's own routes: tests/access/routes/<module>.py, see its __init__.
for _module in MODULES:
    assert not set(_module.ROUTES) & set(ROUTES), f"{_module.__name__} lists a route twice"
    ROUTES.update(_module.ROUTES)
FIGURES = [key for key, how in ROUTES.items() if isinstance(how, dict)]


def test_every_route_is_listed(client):
    from app.main import app
    from app.platform.routes import route_list

    served = {(r["method"], r["path"]) for r in route_list(app)
              if r["path"].startswith((D, V))}
    missing = served - set(ROUTES)
    assert not missing, f"say whether these answer with figures, in ROUTES: {sorted(missing)}"
    assert not set(ROUTES) - served, f"no longer served: {sorted(set(ROUTES) - served)}"


@pytest.fixture
def nobody(anonymous, access_hooks, monkeypatch):
    """The person: every part open, so that only the levels can stop a figure."""
    from dataclasses import replace

    from app.platform import people

    monkeypatch.setitem(people._hooks, "actor", lambda identity: replace(
        access_hooks.build(identity), parts=frozenset(PARTS)))

    def call(method, path, **kwargs):
        headers = as_brain(ME, method, path, pos=NOBODY, perms=[])
        if method != "GET":
            headers["Idempotency-Key"] = uuid4().hex
        return anonymous.request(method, path, headers=headers, **kwargs)

    return call


@pytest.fixture
def stored(client, loads):
    """One of everything that can hold a figure, owned by the person, each with the planted one
    and recorded as read at the group from cash."""
    pub = loads[-1]["id"]
    ids = {k: str(uuid4()) for k in (
        "conversation_id", "message_id", "job_id", "query_id", "brief_id", "report_id",
        "revision_id", "export_id", "dashboard_id", "task_id", "room_id", "finding_id")}
    figure = json_param({"answer": PLANTED, "value": int(PLANTED), "narrative": {"x": PLANTED},
                         "title": "A report"})
    common = {"u": ME, "p": pub, "f": figure, "r": '{"cash": "*"}', **ids}
    spec = json_param({"title": "Mine", "sections": [{"title": "Cash", "tiles": [
        {"measure": "FREE_CASH"}], "charts": [CHART]}]})
    request = json_param({"measure": "FREE_CASH", "filters": {}, "page_filters": {},
                          "scope": {"grants": "*"}})
    with engine("admin").begin() as conn:
        def put(sql, **more):
            conn.execute(text(sql), {**common, **more})

        put("INSERT INTO app.conversations(id,user_id,assistant_type) "
            "VALUES(:conversation_id,:u,'analytics')")
        put("""INSERT INTO app.messages(id,conversation_id,question,response,computed_scope,
                                        computed_reads)
               VALUES(:message_id,:conversation_id,'q',CAST(:f AS jsonb),'*',CAST(:r AS jsonb))""")
        put("""INSERT INTO ops.jobs(id,user_id,kind,publication_id,payload,status,result,
                                    computed_scope,computed_reads)
               VALUES(:job_id,:u,'chat',:p,CAST(:payload AS jsonb),'succeeded',CAST(:f AS jsonb),
                      '*',CAST(:r AS jsonb))""",
            payload=json_param({"message_id": ids["message_id"]}))
        put("""INSERT INTO ops.job_events(job_id,stage,detail) VALUES
               (:job_id,'answer_chunk',CAST(:f AS jsonb)),(:job_id,'explaining',CAST(:f AS jsonb))
            """)
        put("""INSERT INTO ops.jobs(id,user_id,kind,publication_id,payload,status,result,
                                    computed_scope,computed_reads)
               SELECT gen_random_uuid(),:u,k,:p,CAST(:payload AS jsonb),'succeeded',
                      CAST(:f AS jsonb),'*',CAST(:r AS jsonb)
               FROM unnest(ARRAY['report','dashboard']) k""",
            payload=json_param({"report_id": ids["report_id"], "question": "q",
                                "dashboard_id": ids["dashboard_id"], "instruction": "i"}))
        put("""INSERT INTO ops.queries(id,user_id,publication_id,sql_query,parameters,filters,
                                       result,duration_ms,computed_scope,computed_reads)
               VALUES(:query_id,:u,:p,'SELECT 1','{}','{}',CAST(:f AS jsonb),1,'*',
                      CAST(:r AS jsonb))""")
        put("""INSERT INTO app.briefs(id,user_id,day,publication_id,revision,content,
                                      computed_scope,computed_reads)
               VALUES(:brief_id,:u,(now() AT TIME ZONE 'Asia/Dubai')::date,:p,1,
                      CAST(:f AS jsonb),'*',CAST(:r AS jsonb))""")
        put("INSERT INTO app.reports(id,user_id,title) VALUES(:report_id,:u,'A report')")
        put("""INSERT INTO app.report_revisions(id,report_id,revision,publication_id,question,
                   template_id,spec,computed_scope,computed_reads)
               VALUES(:revision_id,:report_id,1,:p,'q','custom',CAST(:f AS jsonb),'*',
                      CAST(:r AS jsonb))""")
        put("""INSERT INTO app.exports(id,user_id,dashboard_spec,relative_path,computed_scope,
                                       computed_reads)
               VALUES(:export_id,:u,CAST(:f AS jsonb),'x/y.xlsx','*',CAST(:r AS jsonb))""")
        put("INSERT INTO app.dashboards(id,user_id,title,template_id) "
            "VALUES(:dashboard_id,:u,'Mine','overview')")
        put("""INSERT INTO app.dashboard_revisions(id,dashboard_id,revision,publication_id,
                   instruction,spec,notes,filters)
               VALUES(gen_random_uuid(),:dashboard_id,1,:p,'i',CAST(:spec AS jsonb),'[]','{}')""",
            spec=spec)
        put("""INSERT INTO app.pins(user_id,title,page,position,kind,element,filters,alert)
               VALUES(:u,'Cash','My dashboard',0,'tile','{"measure":"FREE_CASH"}','{}',
                      '{"op":"above","threshold": 1}')""")
        put("""INSERT INTO app.rooms(id,title,created_by,element,filters,publication_id)
               VALUES(:room_id,'Cash room','cfo',CAST(:e AS jsonb),'{}',:p)""",
            e=json_param({"kind": "tile", "spec": {"measure": "FREE_CASH"}}))
        put("INSERT INTO app.room_members(room_id,user_id) VALUES(:room_id,:u),(:room_id,'cfo')")
        put("""INSERT INTO app.room_messages(room_id,author_id,kind,body,evidence)
               VALUES(:room_id,'cfo','evidence','Look at this',CAST(:e1 AS jsonb)),
                     (:room_id,'cfo','evidence','And this',CAST(:e2 AS jsonb))""",
            e1=json_param({"title": "Free cash", "value": PLANTED, "summary": PLANTED}),
            e2=json_param({"title": "Free cash", "value": PLANTED, "query_id": ids["query_id"]}))
        put("""INSERT INTO app.tasks(id,created_by,title,note,measure_id,request,baseline_value,
                   baseline_publication_id,baseline_as_of,target_op,target_value,current_value,
                   current_as_of,owner_id,watchers,source,room_id)
               SELECT :task_id,'cfo','Raise cash','','FREE_CASH',CAST(:q AS jsonb),:v,:p,b.as_of,
                      'gte',:v,:v,b.as_of,:u,'[]','{}',:room_id
               FROM ops.publications p JOIN ops.batches b ON b.id=p.batch_id WHERE p.id=:p""",
            q=request, v=int(PLANTED))
        put("""INSERT INTO app.task_events(task_id,actor,kind,detail)
               VALUES(:task_id,'cfo','raised',CAST(:d AS jsonb))""",
            d=json_param({"value": PLANTED}))
        put("""INSERT INTO app.findings(id,fingerprint,lens_id,check_id,polarity,severity,status,
                   slice,measures,impact_aed,value,unit,headline,evidence,trust,owner,score,
                   first_publication_id,last_publication_id,surfaced_publication_id,seen_count)
               VALUES(:finding_id,'fp','liquidity_runway','runway','risk','high','open',
                      '{"business":"Development"}',ARRAY['FREE_CASH'],:v,:v,'AED',:h,
                      CAST(:f AS jsonb),'{"state":"certified","label":"x"}','x',1,:p,:p,:p,1)""",
            v=int(PLANTED), h=f"Short by {PLANTED}")
        put("""INSERT INTO ops.lens_runs(id,lens_id,lens_version,publication_id,as_of,status,
                   historical,trust,stats,finished_at)
               SELECT gen_random_uuid(),'liquidity_runway','v',:p,b.as_of,'succeeded',false,
                      '{}',CAST(:s AS jsonb),now()
               FROM ops.publications p JOIN ops.batches b ON b.id=p.batch_id WHERE p.id=:p""",
            s=json_param({"signals": int(PLANTED), "findings": int(PLANTED)}))
        for module in MODULES:
            if hasattr(module, "store"):
                ids.update(module.store(conn, owner=ME, planted=PLANTED, publication_id=pub))
    return ids


NUMBER = re.compile(r"-?\d+(\.\d+)?([eE][+-]?\d+)?")


def figures_in(body, key=""):
    """Every number of 1,000 or more in a JSON answer, with the key it sits under."""
    # A load's `rows` are counts by extract; an answer's `rows` are a list, and are read.
    if key in NOT_FIGURES or (key == "rows" and isinstance(body, dict)):
        return []
    if isinstance(body, dict):
        return [f for k, v in body.items() for f in figures_in(v, k)]
    if isinstance(body, list):
        return [f for v in body for f in figures_in(v, key + "[]")]
    if isinstance(body, bool) or body is None:
        return []
    if isinstance(body, (int, float)) or (isinstance(body, str) and NUMBER.fullmatch(body)):
        return [(key, body)] if abs(float(body)) >= 1000 else []
    return []


def call_for(route, stored):
    method, template = route
    how = ROUTES[route]
    values = {**stored, **how.get("path", {})}
    path = re.sub(r"\{(\w+)\}", lambda m: str(values[m.group(1)]), template)
    return method, path, {k: v for k, v in how.items() if k in ("json", "params")}


@pytest.mark.parametrize("route", FIGURES, ids=lambda r: f"{r[0]} {r[1]}")
def test_a_person_with_no_level_finds_no_figure(nobody, stored, route):
    how = ROUTES[route]
    method, path, kwargs = call_for(route, stored)
    answer = nobody(method, path, **kwargs)
    assert answer.status_code < 500, answer.text
    if how.get("refused"):
        assert answer.status_code in (403, 404), answer.text
    else:
        # Refused for access, or answered: never a call this test got wrong.
        assert answer.status_code in (200, 201, 202, 403), answer.text
    assert PLANTED not in answer.text
    if "json" in answer.headers.get("content-type", ""):
        assert figures_in(answer.json()) == []
    else:
        assert not re.search(r"\d{4,}\.\d", answer.text)


# The same calls as somebody who may see everything: the test would notice a figure.
SHOWS = [("POST", V + "/metrics/query"), ("POST", V + "/drill"), ("GET", V + "/controls"),
         ("GET", V + "/dashboards/standard/{template_id}"), ("POST", V + "/elements/render"),
         ("GET", V + "/findings"), ("GET", V + "/findings/{finding_id}"), ("GET", V + "/lenses"),
         ("GET", V + "/rooms/{room_id}"), ("GET", V + "/tasks"),
         ("GET", V + "/jobs/{job_id}"), ("GET", V + "/queries/{query_id}"),
         ("GET", V + "/messages/{message_id}"), ("GET", V + "/briefs/today"),
         ("GET", V + "/reports/{report_id}"), ("GET", V + "/dashboards/{dashboard_id}"),
         ("GET", D + "/figures"), ("GET", D + "/figures/transactions"), ("GET", V + "/pins"),
         *(route for module in MODULES for route in getattr(module, "SHOWS", []))]


@pytest.mark.parametrize("route", SHOWS, ids=lambda r: f"{r[0]} {r[1]}")
def test_the_same_call_shows_a_figure_to_somebody_who_opens_every_domain(anonymous, stored, route):
    method, path, kwargs = call_for(route, stored)
    answer = anonymous.request(method, path, headers=as_brain(
        ME, method, path, pos=[{"role": "cfo", "at": "group", "ref": None}],
        perms=["databoards:publish", "datarooms:open", "data.connections:manage"]), **kwargs)
    assert answer.status_code == 200, answer.text
    assert PLANTED in answer.text or figures_in(answer.json())


def test_the_detector_reads_numbers_and_text():
    found = figures_in(json.loads(
        '{"rows":[{"free_cash":"-1234.50","n":5000}],"b":"2026-10-01","quality":{"rows":9999}}'))
    assert found == [("free_cash", "-1234.50"), ("n", 5000)]
