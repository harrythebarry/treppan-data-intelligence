"""Figures through the product API: values equal the independent oracle; scope and levels cut
them (view, tracked, export); slices name only what the caller's access wholly covers."""

from decimal import Decimal

import pytest
from sqlalchemy import text

from app.db import engine
from tests.access.conftest import as_brain

D = "/api/data/v1"


def dec(value):
    return None if value is None else Decimal(str(value))


@pytest.fixture
def oracle(oracles, loads):
    return oracles[str(loads[-1]["as_of"])]


def get(anonymous, who, path, **params):
    return anonymous.get(path, params=params, headers=as_brain(who, "GET", path))


def test_a_group_figure_and_a_project_figure_equal_the_oracle(client, oracle):
    cash = client.get(D + "/figures", params={"kpi": "FREE_CASH"}).json()
    assert dec(cash["value"]) == oracle.value("FREE_CASH", period="year_to_date")
    assert cash["slice"] == "Group" and cash["unit"] == "aed" and cash["load"]["stale"] is False
    assert len(cash["trend"]) == 6 and cash["prev"] is not None
    assert dec(cash["change"]) == dec(cash["value"]) - dec(cash["prev"])
    tower = client.get(D + "/figures", params={"kpi": "COLLECTIONS_VS_PLAN",
                                               "slice": "Tréppan Tower"}).json()
    assert tower["slice"] == "Treppan Tower"
    assert dec(tower["value"]) == oracle.value("COLLECTIONS_VS_PLAN", period="year_to_date",
                                               page={"project": "TRT"})
    hospitality = client.get(D + "/figures", params={"kpi": "AR_OPEN", "slice": "Hospitality"})
    assert dec(hospitality.json()["value"]) == oracle.value("AR_OPEN",
                                                            page={"business": "Hospitality"})


def test_a_person_at_one_company_reads_its_figures_cut_to_it_and_nothing_else(anonymous, oracle):
    group = get(anonymous, "hana", D + "/figures", kpi="AR_OPEN").json()
    scope = {"businesses": ["Development"], "projects": None}
    assert dec(group["value"]) == oracle.value("AR_OPEN", scope=scope)
    assert dec(group["value"]) < oracle.value("AR_OPEN")
    other = get(anonymous, "hana", D + "/figures", kpi="AR_OPEN", slice="Hospitality")
    assert other.status_code == 403 and other.json()["code"] == "out_of_scope"
    cash = get(anonymous, "hana", D + "/figures", kpi="FREE_CASH")
    assert cash.status_code == 403
    dims = get(anonymous, "hana", D + "/dimensions").json()
    assert dims["companies"] == ["Development"]
    assert {p["company"] for p in dims["projects"]} == {"Development"}
    assert any(p["id"] == "year_to_date" for p in dims["periods"])


def test_a_project_scope_cannot_read_its_business_as_a_slice(anonymous):
    with engine("admin").begin() as conn:
        conn.execute(text("SELECT 1"))
    lead = as_brain("layla", "GET", D + "/figures",
                    pos=[{"role": "recv", "at": "company", "ref": "co-development"}])
    assert anonymous.get(D + "/figures", params={"kpi": "AR_OPEN", "slice": "Development"},
                         headers=lead).status_code == 200
    narrow = as_brain("layla", "GET", D + "/figures",
                      pos=[{"role": "lead", "at": "project", "ref": "prj-trt"}])
    refused = anonymous.get(D + "/figures", params={"kpi": "AR_OPEN", "slice": "Development"},
                            headers=narrow)
    assert refused.status_code == 403


def raise_task(owner, measure, project=None, watchers=()):
    """A task Brain holds, linked to a figure as the tasks module links it. Answers the task's id."""
    import json
    from uuid import uuid4

    from app.modules.figures import service

    page = {"project": project} if project else {}
    name = service.locate(service.active_load(), project)[0]
    with engine("admin").begin() as conn:
        return conn.execute(text(
            """INSERT INTO di.tasks_links(status,task_id,title,kpi,slice,request,op,target,raised_publication_id,
                                          raised_as_of,project_id,place,owner,raiser,watchers,due,created_by)
               SELECT 'linked',:t,'Bring collections back on plan',:m,:s,CAST(:r AS jsonb),'gte',90,p.publication_id,
                      current_date,'prj-trt','Finance operations',:o,'rania',CAST(:w AS jsonb),current_date+30,'rania'
               FROM ops.active_publication p RETURNING task_id"""),
            {"t": f"tsk-{uuid4().hex[:12]}", "m": measure, "s": name, "o": owner, "w": json.dumps(list(watchers)),
             "r": json.dumps({"page": page, "scope": "*", "period": "year_to_date"})}).scalar_one()


def test_tracked_opens_only_the_tracked_figure_on_its_slice(anonymous, oracle):
    path = D + "/figures"
    before = get(anonymous, "layla", path, kpi="COLLECTIONS_VS_PLAN", slice="Treppan Tower")
    assert before.status_code == 403
    task = raise_task("layla", "COLLECTIONS_VS_PLAN", "TRT")
    seen = get(anonymous, "layla", path, kpi="COLLECTIONS_VS_PLAN", slice="Tréppan Tower")
    assert seen.status_code == 200
    assert dec(seen.json()["value"]) == oracle.value(
        "COLLECTIONS_VS_PLAN", period="year_to_date", page={"project": "TRT"},
        scope={"businesses": ["Development"], "projects": ["TRT"]})
    assert get(anonymous, "layla", path, kpi="COLLECTIONS_VS_PLAN").status_code == 403
    assert get(anonymous, "layla", path, kpi="AR_OPEN", slice="Treppan Tower").status_code == 403
    me = get(anonymous, "layla", D + "/access/me").json()
    assert me["tracked"] == [{"id": task, "kpi": "COLLECTIONS_VS_PLAN", "slice": "Treppan Tower",
                              "owner": "layla", "raiser": "rania", "watchers": []}]
    widget = f"w-tracked-{task}"
    data = get(anonymous, "layla", D + f"/widgets/{widget}/data").json()
    assert data["kind"] == "kpi" and data["figure"]["value"] == seen.json()["value"]
    assert get(anonymous, "layla", D + "/widgets/w-overview-collections-trend/data").status_code == 403
    rows = get(anonymous, "layla", D + "/figures/transactions", kpi="COLLECTIONS_VS_PLAN",
               slice="Treppan Tower")
    assert rows.status_code == 403
    export_path = D + f"/widgets/{widget}:export"
    refused = anonymous.post(export_path, json={}, headers=as_brain("layla", "POST", export_path)
                             | {"Idempotency-Key": "e1"})
    assert refused.status_code == 403
    evidence = get(anonymous, "layla", D + "/evidence/figure", kpi="COLLECTIONS_VS_PLAN",
                   slice="Treppan Tower").json()
    assert "figure" in evidence and evidence["transactions"] == [] and evidence["hiddenCount"] == 1
    # A watcher sees it too; somebody else at the same project does not.
    raise_task("karim", "COLLECTIONS_VS_PLAN", "TRT", watchers=["yousef"])
    assert get(anonymous, "yousef", path, kpi="COLLECTIONS_VS_PLAN",
               slice="Treppan Tower").status_code == 200
    assert get(anonymous, "daniel", path, kpi="COLLECTIONS_VS_PLAN",
               slice="Treppan Tower").status_code == 403


def test_view_cannot_export_and_export_is_watermarked_cut_and_audited(anonymous, client):
    path = D + "/widgets/w-overview-result-by-business:export"
    ceo = anonymous.post(path, json={}, headers=as_brain("yusuf", "POST", path)
                         | {"Idempotency-Key": "x1"})
    assert ceo.status_code == 403 and ceo.json()["code"] == "out_of_scope"
    done = anonymous.post(path, json={}, headers=as_brain("rania", "POST", path)
                          | {"Idempotency-Key": "x2"})
    assert done.status_code == 200, done.text
    body = done.json()
    assert body["mime"] == "text/csv" and body["filename"].startswith("w-overview-result-by-business-")
    lines = body["content"].splitlines()
    assert lines[0].startswith("# Exported by Rania Aziz on ")
    assert lines[1] == "label,value" and len(lines) == 2 + 6
    with engine().connect() as conn:
        actions = [r[0] for r in conn.execute(text(
            "SELECT actor FROM di.audit WHERE action='widget.exported'"))]
    assert actions == ["rania"]
    hana_path = D + "/widgets/w-receivables-ageing-by-project:export"
    hana = anonymous.post(hana_path, json={}, headers=as_brain("hana", "POST", hana_path)
                          | {"Idempotency-Key": "x3"})
    assert hana.status_code == 200
    assert all("Hospitality" not in line for line in hana.json()["content"].splitlines()[2:])


def test_the_kpi_catalogue_carries_no_figure_and_says_what_the_caller_sees(anonymous):
    kpis = get(anonymous, "hana", D + "/kpis", limit=100).json()
    assert kpis["next"] is None and len(kpis["items"]) == 47
    ar = next(k for k in kpis["items"] if k["id"] == "AR_OPEN")
    assert ar["domain"] == "receivables" and ar["visible"] is True and "value" not in ar
    cash = get(anonymous, "hana", D + "/kpis/FREE_CASH").json()
    assert cash["visible"] is False and cash["unit"] == "aed" and cash["owner"] == "Treasury"
    assert get(anonymous, "hana", D + "/kpis/NOPE").status_code == 404
    first = get(anonymous, "hana", D + "/kpis", limit=20).json()
    second = get(anonymous, "hana", D + "/kpis", limit=20, cursor=first["next"]).json()
    assert [k["id"] for k in first["items"]][-1] != second["items"][0]["id"]


def test_evidence_on_a_figure_gives_definition_load_figure_and_rows(client):
    body = client.get(D + "/evidence/figure", params={"kpi": "AR_OVERDUE",
                                                      "slice": "Treppan Tower"}).json()
    assert body["kpi"]["id"] == "AR_OVERDUE" and body["slice"] == "Treppan Tower"
    assert body["definition"] and body["load"]["id"] and body["figure"]["value"] is not None
    assert 0 < len(body["transactions"]) <= 10
    assert all(t["where"] == "Treppan Tower" for t in body["transactions"])
    assert body["hiddenCount"] == 0 and body["around"] == []


def test_every_number_in_a_figure_and_its_rows_is_a_json_number(client):
    figure = client.get(D + "/figures", params={"kpi": "AR_OPEN"}).json()
    for value in (figure["value"], figure["prev"], figure["change"], *figure["trend"]):
        assert type(value) in (int, float), value
    rows = client.get(D + "/figures/transactions", params={"kpi": "AR_OPEN"}).json()["rows"]
    assert rows and all(type(r["open_aed"]) in (int, float) for r in rows)
    evidence = client.get(D + "/evidence/figure", params={"kpi": "AR_OPEN"}).json()
    assert all(type(t["amount"]) in (int, float) for t in evidence["transactions"])


def test_an_unknown_slice_or_kpi_is_not_found(client):
    assert client.get(D + "/figures", params={"kpi": "AR_OPEN", "slice": "Atlantis"}).status_code == 404
    assert client.get(D + "/figures", params={"kpi": "NOPE"}).status_code == 404
    cut = client.get(D + "/figures", params={"kpi": "NET_VAT", "slice": "Treppan Tower"})
    assert cut.status_code == 422


def test_a_tracked_figure_is_one_number_with_no_history(anonymous, loads):
    raise_task("layla", "COLLECTIONS_VS_PLAN", "TRT")
    path, asked = D + "/figures", {"kpi": "COLLECTIONS_VS_PLAN", "slice": "Treppan Tower"}
    seen = get(anonymous, "layla", path, **asked).json()
    assert seen["trend"] == [] and seen["prev"] is None
    assert get(anonymous, "layla", path, **asked, period="last_quarter").status_code == 403
    assert get(anonymous, "layla", path, **asked, load=str(loads[0]["id"])).status_code == 403


def test_a_figure_cut_to_the_access_says_what_it_covers(anonymous, oracle):
    cut = get(anonymous, "hana", D + "/figures", kpi="AR_OPEN").json()
    assert cut["within"] == ["Development"]
    assert dec(cut["value"]) == oracle.value("AR_OPEN", scope={"businesses": ["Development"]})
    assert not get(anonymous, "rania", D + "/figures", kpi="AR_OPEN").json().get("within")
