"""Levels and rows go together (docs/ARCHITECTURE.md section 4): a level from one role applies only
where that role is held, on the product API, the engine API, exploratory SQL, exports and jobs."""

from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy import text

from app.db import engine, json_param, one
from app.platform.actor import ScopeGrant, acting_as
from tests.access.conftest import as_brain
from tests.conftest import as_persona

D, V = "/api/data/v1", "/api/v1"
HOSPITALITY, DEVELOPMENT = "co-hospitality", "co-development"


def held(role, at, ref=None):
    return {"role": role, "at": at, "ref": ref}


# A finance controller at Hospitality who also leads a Development project.
MIXED = [held("fc", "company", HOSPITALITY), held("lead", "project", "prj-trt")]
# Receivables at Development (export), and a view of everything at Hospitality.
EXPORTS = [held("recv", "company", DEVELOPMENT), held("ceo", "company", HOSPITALITY)]
NOTHING = [held("data_admin", "group")]


def ask(client, pos, method, path, perms=(), **kwargs):
    headers = as_brain("yousef", method, path, pos=pos, perms=list(perms))
    if method != "GET" and path.startswith(D):
        headers["Idempotency-Key"] = uuid4().hex
    return client.request(method, path, headers=headers, **kwargs)


def actor_of(pos, perms=()):
    from app.modules.access.service import build
    from app.platform.people import Identity

    return build(Identity.from_claims({"sub": "yousef", "name": "Yousef", "pos": pos,
                                       "perms": list(perms)}))


def query(measures, **request):
    return {"request": {"measures": measures, **request}}


def whole(client, measure, **filters):
    """The figure as the CFO reads it."""
    body = client.post(V + "/metrics/query", json=dict(query([measure]), filters=filters))
    assert body.status_code == 200, body.text
    return Decimal(str(body.json()["rows"][0][measure.lower()]))


def test_cash_is_open_only_where_the_role_that_opens_it_is_held(client, anonymous):
    there, everywhere = whole(client, "CASH_BALANCE", business="Hospitality"), \
        whole(client, "CASH_BALANCE")
    assert there != everywhere and there != 0
    # The product API.
    figure = ask(anonymous, MIXED, "GET", D + "/figures", params={"kpi": "CASH_BALANCE"}).json()
    assert Decimal(str(figure["value"])) == there and figure["within"] == ["Hospitality"]
    for slice_ in ("Development", "Treppan Tower"):
        refused = ask(anonymous, MIXED, "GET", D + "/figures",
                      params={"kpi": "CASH_BALANCE", "slice": slice_})
        assert refused.status_code == 403 and refused.json()["code"] == "out_of_scope"
    # The engine API: the total, a breakdown, and a filter to the other company.
    path = V + "/metrics/query"
    total = ask(anonymous, MIXED, "POST", path, json=query(["CASH_BALANCE"])).json()
    assert Decimal(str(total["rows"][0]["cash_balance"])) == there
    by = ask(anonymous, MIXED, "POST", path,
             json=query(["CASH_BALANCE"], group_by=["business"])).json()
    assert [r["business"] for r in by["rows"]] == ["Hospitality"]
    other = ask(anonymous, MIXED, "POST", path, json=dict(
        query(["CASH_BALANCE"], group_by=["project"]), filters={"business": "Development"}))
    assert other.json()["rows"] == []
    # The rows behind it.
    drilled = ask(anonymous, MIXED, "POST", V + "/drill",
                  json={"measure": "CASH_RECEIPTS", "breakdown": "business", "limit": 200}).json()
    assert {r["business"] for r in drilled["breakdown"]["rows"]} == {"Hospitality"}
    mine = client.post(V + "/drill", json={"measure": "CASH_RECEIPTS", "page_filters": {
        "business": "Hospitality"}, "limit": 200}).json()
    assert drilled["rows_closed"] is False and drilled["row_total"] == mine["row_total"] > 0


def test_exploratory_sql_is_read_with_the_domains_of_the_views_it_names(loads):
    from app.platform.errors import DataError
    from app.query import execute_query

    def businesses(view):
        rows = execute_query(f"SELECT business, COUNT(*) AS n FROM analytics.{view} "
                             "GROUP BY business", {}, loads[-1])["rows"]
        return {r["business"] for r in rows}

    with acting_as(actor_of(MIXED)):
        assert businesses("v_cash_movements") == {"Hospitality"}
        # Project exposure mixes projects, cash and receivables: only what all three cover.
        assert businesses("v_project_exposure") <= {"Hospitality"}
    with acting_as(actor_of([held("recv", "company", DEVELOPMENT)])):
        assert businesses("v_receivables") == {"Development"}
        for view in ("v_cash_movements", "v_project_exposure", "v_gl"):
            with pytest.raises(DataError) as refused:
                businesses(view)
            assert refused.value.code == "out_of_scope"


def test_a_request_over_several_domains_has_the_rows_every_one_covers(anonymous):
    pos = [held("fc", "company", HOSPITALITY), held("recv", "company", DEVELOPMENT)]
    path = V + "/metrics/query"
    rows = ask(anonymous, pos, "POST", path,
               json=query(["AR_OPEN"], group_by=["business"])).json()["rows"]
    assert {r["business"] for r in rows} == {"Development", "Hospitality"}
    both = ask(anonymous, pos, "POST", path,
               json=query(["AR_OPEN", "CASH_BALANCE"], group_by=["business"])).json()["rows"]
    assert {r["business"] for r in both} == {"Hospitality"}


def test_a_download_holds_only_what_may_be_exported(client, anonymous):
    path = V + "/drill/export"
    body = {"measure": "AR_OPEN"}
    both = ask(anonymous, EXPORTS, "POST", V + "/drill", json=dict(body, limit=200)).json()
    mine = client.post(V + "/drill", json=dict(body, limit=200, page_filters={
        "business": "Development"})).json()
    assert both["row_total"] > mine["row_total"]
    exported = ask(anonymous, EXPORTS, "POST", path, json=body)
    assert exported.status_code == 200
    assert len(exported.text.strip().splitlines()) - 1 == min(mine["row_total"], 1000)
    # View alone downloads nothing; nor does another domain's export.
    for pos, measure in (([held("ceo", "group")], "AR_OPEN"), (EXPORTS, "CASH_RECEIPTS")):
        refused = ask(anonymous, pos, "POST", path, json={"measure": measure})
        assert refused.status_code == 403
        assert refused.json()["error"]["code"] == "out_of_scope"


def test_a_widget_exports_only_where_export_is_held(client, anonymous):
    path = D + "/widgets/w-receivables-outstanding:export"
    widgets = ask(anonymous, EXPORTS, "GET", D + "/widgets").json()
    items = widgets["items"] if isinstance(widgets, dict) else widgets
    widget = next(w for w in items if w["kpi"] == "AR_OPEN" and w["type"] == "kpi")
    path = D + f"/widgets/{widget['id']}:export"
    refused = ask(anonymous, EXPORTS, "POST", path, json={"company": "Hospitality"})
    assert refused.status_code in (403, 422)
    answer = ask(anonymous, EXPORTS, "POST", path, json={})
    assert answer.status_code == 200, answer.text
    assert str(whole(client, "AR_OPEN", business="Development")).rstrip("0").rstrip(".") in \
        answer.text.replace('\\"', "")


# -- per tile ---------------------------------------------------------------------------------
def elements(dashboard):
    return [e for s in dashboard["sections"] for e in [*s["tiles"], *s["charts"]]]


def measures_of(element):
    return element["request"]["measures"]


def test_a_standard_dashboard_closes_the_tiles_outside_access_and_answers_the_rest(
        client, anonymous):
    from app.modules.figures.domains import domains_of_measures

    path = V + "/dashboards/standard/overview"
    full = elements(client.get(path).json())
    assert full and not any("closed" in e for e in full)
    answer = ask(anonymous, [held("recv", "company", DEVELOPMENT)], "GET", path)
    assert answer.status_code == 200, answer.text
    cut = elements(answer.json())
    assert len(cut) == len(full)
    opened = closed = 0
    for was, now in zip(full, cut, strict=True):
        assert (now.get("label") or now["title"]) == (was.get("label") or was["title"])
        if set(domains_of_measures(measures_of(now))) <= {"receivables", "sales", "work"}:
            opened += 1
            assert "closed" not in now
            continue
        closed += 1
        assert now["closed"] == {"reason": "out_of_scope", "label": "Outside your data access"}
        if "data" in now:
            assert now["data"]["rows"] == [] and now["data"]["closed"] is True
            assert now["drill"] is None and now["note"] == "Outside your data access."
            assert set(now) >= set(was)
        else:
            assert set(now) == set(was) | {"closed"}
            for key in ("value", "compare", "trend", "query_id"):
                assert now[key] is None
    assert opened and closed


def test_a_stored_dashboard_closes_tiles_too_and_one_element_alone_is_refused(anonymous):
    pos = [held("recv", "company", DEVELOPMENT)]
    made = ask(anonymous, pos, "POST", V + "/dashboards/from-template",
               json={"template_id": "overview"})
    assert made.status_code == 201, made.text
    drawn = ask(anonymous, pos, "GET", f"{V}/dashboards/{made.json()['dashboard_id']}/render")
    assert drawn.status_code == 200
    states = {bool(e.get("closed")) for e in elements(drawn.json()["dashboard"])}
    assert states == {True, False}
    alone = ask(anonymous, pos, "POST", V + "/elements/render",
                json={"kind": "tile", "element": {"measure": "FREE_CASH"}})
    assert alone.status_code == 403 and alone.json()["error"]["code"] == "out_of_scope"


# -- what is stored ---------------------------------------------------------------------------
def test_a_stored_query_is_hidden_when_the_level_or_the_place_is_gone(anonymous):
    pos = [held("recv", "company", DEVELOPMENT)]
    made = ask(anonymous, pos, "POST", V + "/metrics/query", json=query(["AR_OPEN"])).json()
    path = f"{V}/queries/{made['query_id']}"
    stored = one("SELECT computed_scope,computed_reads FROM ops.queries WHERE id=:i",
                 {"i": made["query_id"]})
    assert list(stored["computed_reads"]) == ["receivables"]
    shown = ask(anonymous, pos, "GET", path)
    assert shown.status_code == 200
    assert not {"computed_scope", "computed_reads"} & set(shown.json())
    for later in ([held("lead", "project", "prj-trt")], NOTHING,
                  [held("recv", "company", HOSPITALITY)],
                  # The whole group, and receivables only as tracked: the place, not the level.
                  [held("hod", "department", "dep-dev-sales")]):
        hidden = ask(anonymous, later, "GET", path)
        assert hidden.status_code == 403 and hidden.json()["error"]["code"] == "out_of_scope"


def test_a_row_with_no_domains_recorded_opens_only_for_every_domain_at_the_group():
    from app.platform import results

    cfo, controller = actor_of([held("cfo", "group")]), actor_of([held("fc", "company",
                                                                       HOSPITALITY)])
    assert results.visible("*", cfo) and results.visible(None, cfo)
    assert not results.visible(controller.grants_setting, controller)
    assert not results.visible("*", actor_of([held("recv", "company", DEVELOPMENT)]))
    assert results.visible("*", cfo, reads={"vat": "*"}, minimum="export")
    assert not results.visible("*", actor_of([held("ceo", "group")]), reads={"vat": "*"},
                               minimum="export")


def test_an_export_needs_export_when_asked_for_drawn_and_downloaded(client, anonymous, loads,
                                                                     monkeypatch, tmp_path):
    from app import worker
    from app.jobs import claim
    from app.platform import people
    from tests.fakes import FakeModels

    path = V + "/dashboards/standard/overview/exports"
    refused = ask(anonymous, [held("ceo", "group")], "POST", path, json={"format": "xlsx"})
    assert refused.status_code == 403 and refused.json()["error"]["code"] == "out_of_scope"
    assert one("SELECT count(*) AS n FROM app.exports")["n"] == 0
    asked = ask(anonymous, EXPORTS, "POST", path, json={"format": "xlsx"})
    assert asked.status_code == 202, asked.text
    identifier = asked.json()["resources"]["export_id"]
    row = one("SELECT * FROM app.exports WHERE id=:i", {"i": identifier})
    assert set(row["computed_reads"]) <= {"receivables", "sales"}
    assert all("Hospitality" not in v for v in row["computed_reads"].values())
    assert any(e.get("closed") for e in elements(row["dashboard_spec"]))
    holds = {"pos": [held("ceo", "company", HOSPITALITY), held("ceo", "company", DEVELOPMENT)]}
    people.set_people_source(lambda pid: {"name": "Yousef", "perms": [],
                                          "positions": holds["pos"]})
    try:
        # Export was taken away before the worker got to it.
        worker.handle(claim(), FakeModels())
        job = one("SELECT status,error FROM ops.jobs WHERE id=:i", {"i": asked.json()["job_id"]})
        assert job["status"] == "failed" and job["error"]["code"] == "out_of_scope"
        holds["pos"] = EXPORTS
        again = ask(anonymous, EXPORTS, "POST",
                    f"{V}/jobs/{asked.json()['job_id']}/retry")
        assert again.status_code == 202, again.text
        worker.handle(claim(), FakeModels())
    finally:
        people.set_people_source(None)
    job = one("SELECT status,error FROM ops.jobs WHERE id=:i", {"i": asked.json()["job_id"]})
    assert job["status"] == "succeeded", job
    download = f"{V}/exports/{identifier}/download"
    assert ask(anonymous, EXPORTS, "GET", download).status_code == 200
    for later in ([held("ceo", "company", DEVELOPMENT), held("ceo", "company", HOSPITALITY)],
                  NOTHING):
        assert ask(anonymous, later, "GET", download).status_code == 403


def test_a_job_result_is_shown_only_while_its_access_is_held(anonymous, loads):
    from app.jobs import finish
    from app.semantic_model import run_request

    pos = [held("recv", "company", DEVELOPMENT)]
    identifier, lease = uuid4(), uuid4()
    with engine().begin() as conn:
        conn.execute(text(
            """INSERT INTO ops.jobs(id,user_id,kind,publication_id,payload,status,lease_token,
                                    lease_until)
               VALUES(:i,'yousef','insight',:p,'{}','running',:l,now()+interval '1 minute')"""),
            {"i": identifier, "p": loads[-1]["id"], "l": lease})
        conn.execute(text("""INSERT INTO ops.job_events(job_id,stage,detail)
                             VALUES(:i,'answer_chunk','{"text":"figure words","attempt": 0}')"""),
                     {"i": identifier})
    from app.platform.actor import reset_actor, set_actor

    token = set_actor(actor_of(pos))
    try:
        run_request(loads[-1], {"measures": ["AR_OPEN"]}, job_id=identifier)
        assert finish({"id": identifier, "lease_token": lease, "payload": {}, "attempts": 1},
                      {"status": "succeeded", "answer": "figure words"})
    finally:
        reset_actor(token)
    path = f"{V}/jobs/{identifier}"
    mine = ask(anonymous, pos, "GET", path).json()
    assert mine["result"]["answer"] == "figure words" and "hidden" not in mine
    later = ask(anonymous, NOTHING, "GET", path).json()
    assert later["result"] is None and later["hidden"] == "out_of_scope"
    assert later["status"] == "succeeded"
    assert "figure words" in ask(anonymous, pos, "GET", path + "/events").text
    assert "figure words" not in ask(anonymous, NOTHING, "GET", path + "/events").text


def test_a_job_for_a_person_is_not_exempt_and_a_system_actor_is(loads):
    from app.lenses import FULL_ACCESS
    from app.platform.actor import system_actor
    from app.platform.errors import DataError
    from app.semantic_model import run_request

    asked = {"measures": ["CASH_BALANCE"], "group_by": ["business"]}
    with acting_as(actor_of(MIXED)):       # whatever scope the job's code asks for
        rows = run_request(loads[-1], asked, scope=FULL_ACCESS)["rows"]
        assert {r["business"] for r in rows} == {"Hospitality"}
    with acting_as(actor_of([held("lead", "project", "prj-trt")])), pytest.raises(DataError):
        run_request(loads[-1], asked, scope=FULL_ACCESS)
    with acting_as(system_actor("system:lens")):
        rows = run_request(loads[-1], asked, scope=FULL_ACCESS)["rows"]
        assert {"Hospitality", "Development"} <= {r["business"] for r in rows}


# -- activation, tasks, findings, names ---------------------------------------------------------
def test_a_data_administrator_activates_a_load_and_learns_no_figure(client, anonymous, loads):
    raised = client.post(V + "/tasks", json={"title": "Raise free cash", "measure": "FREE_CASH",
                                             "target_op": "gte", "target_value": 1,
                                             "owner_id": "cfo"})
    assert raised.status_code == 201, raised.text
    before = one("SELECT count(*) AS n FROM ops.queries WHERE user_id='yousef'")["n"]
    path = f"{V}/loads/{loads[0]['id']}/activate"
    done = ask(anonymous, NOTHING, "POST", path)
    assert done.status_code == 200
    assert set(done.json()) == {"publication_id", "as_of", "label"}
    path = f"{V}/loads/{loads[-1]['id']}/activate"
    assert ask(anonymous, NOTHING, "POST", path).status_code == 200
    with engine().connect() as conn:
        activated = [dict(r) for r in conn.execute(text(
            "SELECT * FROM di.audit WHERE action='load.activated' ORDER BY id")).mappings()]
        assert [a["actor"] for a in activated] == ["yousef", "yousef"]
        assert {r[0] for r in conn.execute(text(
            "SELECT DISTINCT user_id FROM ops.jobs WHERE kind='lens_run'"))} == {"system:lens"}
    assert one("SELECT count(*) AS n FROM ops.queries WHERE user_id='yousef'")["n"] == before


def raise_task(client, owner="yousef", project="TRT", measure="AR_OPEN"):
    """A task the CFO raised on a project's figure, then handed to a person Brain knows."""
    made = client.post(V + "/tasks", json={
        "title": "Collect", "measure": measure, "page_filters": {"project": project},
        "target_op": "lte", "target_value": 123457, "owner_id": "cfo"})
    assert made.status_code == 201, made.text
    with engine().begin() as conn:
        conn.execute(text("UPDATE app.tasks SET owner_id=:o WHERE id=:i"),
                     {"o": owner, "i": made.json()["id"]})
    return made.json()["id"]


def test_tracked_opens_the_figure_of_ones_own_task_and_nothing_else(client, anonymous):
    lead = [held("lead", "project", "prj-trt")]
    mine, others = raise_task(client), raise_task(client, owner="cfo")
    closed = raise_task(client, measure="CASH_EXPOSURE")        # projects: tracked for a lead
    none = raise_task(client, measure="CASH_RECEIPTS")          # cash: no level at all
    listed = {t["id"]: t for t in ask(anonymous, lead, "GET", V + "/tasks").json()["tasks"]}
    assert others not in listed and {mine, closed, none} == set(listed)
    assert listed[mine]["current_value"] and listed[mine]["figure_level"] == "tracked"
    assert listed[closed]["current_value"] is not None
    for key in ("baseline_value", "current_value", "target_value", "progress"):
        assert listed[none][key] is None
    assert listed[none]["closed"] is True
    one_task = ask(anonymous, lead, "GET", f"{V}/tasks/{mine}").json()
    assert one_task["history"] == []          # raised, now and the target only
    shut = ask(anonymous, lead, "GET", f"{V}/tasks/{none}").json()
    assert all("value" not in (e["detail"] or {}) for e in shut["events"])
    # The same figure read directly is not a tracked figure.
    direct = ask(anonymous, lead, "POST", V + "/metrics/query", json=query(["AR_OPEN"]))
    assert direct.status_code == 403
    # With no level at all, the person's own tasks keep their words and lose their numbers.
    shut = ask(anonymous, NOTHING, "GET", V + "/tasks").json()["tasks"]
    assert shut and all(t["closed"] and t["current_value"] is None for t in shut)


def put_finding(loads, measures, slice_, headline):
    with engine("admin").begin() as conn:
        return conn.execute(text(
            """INSERT INTO app.findings(fingerprint,lens_id,check_id,polarity,severity,status,
                   slice,measures,impact_aed,value,unit,headline,evidence,trust,owner,score,
                   first_publication_id,last_publication_id,seen_count)
               VALUES(:fp,'collections_watch','x','risk','high','open',CAST(:s AS jsonb),:m,
                      7654321,7654321,'AED',:h,'{}','{"state":"certified","label":"x"}','x',1,
                      :p,:p,1) RETURNING id"""),
            {"fp": uuid4().hex, "s": json_param(slice_), "m": measures, "h": headline,
             "p": loads[-1]["id"]}).scalar_one()


def test_a_finding_on_a_closed_domain_is_left_out_without_a_trace(anonymous, loads):
    dev = {"business": "Development"}
    put_finding(loads, ["AR_OPEN"], dev, "Receivables finding")
    cash = put_finding(loads, ["AR_OPEN", "FREE_CASH"], dev, "Cash finding")
    put_finding(loads, ["AR_OPEN"], {"business": "Trading"}, "Trading finding")
    pos = [held("recv", "company", DEVELOPMENT)]
    body = ask(anonymous, pos, "GET", V + "/findings").json()
    assert [f["headline"] for f in body["findings"]] == ["Receivables finding"]
    assert body["total"] == 1
    assert ask(anonymous, pos, "GET", f"{V}/findings/{cash}").status_code == 404
    lenses = ask(anonymous, pos, "GET", V + "/lenses").json()["lenses"]
    assert sum(x["open"]["high"] for x in lenses) == 1
    assert all("stats" not in (x["run"] or {}) for x in lenses)
    refused = ask(anonymous, pos, "POST", V + "/lenses/collections_watch/run")
    assert refused.status_code == 403
    # Cash is open to a controller at Hospitality, not at Development.
    mixed = ask(anonymous, [held("fc", "company", HOSPITALITY), *pos], "GET", V + "/findings")
    assert [f["headline"] for f in mixed.json()["findings"]] == ["Receivables finding"]


def test_customer_and_vendor_names_come_only_from_open_domains(client, anonymous):
    path = V + "/filters/values"

    def names(pos, dimension):
        body = ask(anonymous, pos, "GET", path, params={"dimension": dimension}).json()
        return set(body["dimensions"][dimension]["values"])

    everyone = set(client.get(path, params={"dimension": "customer"}).json()
                   ["dimensions"]["customer"]["values"])
    recv = [held("recv", "company", DEVELOPMENT)]
    assert names(recv, "customer") and names(recv, "customer") <= everyone
    assert names(recv, "vendor") == set()
    assert names(NOTHING, "customer") == names(NOTHING, "vendor") == set()


def test_effective_access_says_where_each_domain_is_open_and_what_opened_each_part(client):
    from app.modules.access.service import effective_access, read_state

    roles, mappings = read_state()
    found = effective_access(actor_of(MIXED).positions, {"databoards:publish",
                                                         "data.access:manage"}, roles, mappings)
    assert found.opened_by["publish"] == ["role", "brain"]      # fc grants it, and so does Brain
    assert found.opened_by["admin"] == ["brain"] and found.opened_by["boards"] == ["role"]
    assert found.opens["cash"]["view"] == (ScopeGrant("Hospitality", None),)
    assert found.levels["cash"] == "view"


def test_a_dev_persona_keeps_its_rows_and_levels(client):
    head = client.post(V + "/metrics/query", headers=as_persona("hospitality_head"),
                       json=query(["CASH_BALANCE"], group_by=["business"])).json()
    assert [r["business"] for r in head["rows"]] == ["Hospitality"]
