"""Dashboards from a prompt: create, revise, draw on a later load, save, share, export."""

from io import BytesIO

from openpyxl import load_workbook

from app.jobs import claim, get_job
from app.worker import handle
from tests.conftest import SOURCES, as_persona
from tests.fakes import FakeModels

P = "/api/v1"


def run(client, accepted, model=None):
    assert accepted.status_code == 202, accepted.text
    job = claim()
    assert str(job["id"]) == accepted.json()["job_id"]
    handle(job, model or FakeModels())
    row = get_job(job["id"])
    assert row["status"] in ("succeeded", "needs_clarification"), row["error"]
    return row["result"]


def tiles(rendered):
    return {t["id"]: t["value"] for s in rendered["sections"] for t in s["tiles"]}


def test_studio_lifecycle(client, loads):
    client.post(f"{P}/loads/{loads[1]['id']}/activate", headers=SOURCES)
    accepted = client.post(P + "/dashboards", json={
        "instruction": "Receivables by project, and add collections against plan by month",
        "template_id": "receivables", "filters": {"business": "Development"}})
    dashboard_id = accepted.json()["resources"]["dashboard_id"]
    first = run(client, accepted)
    assert first["status"] == "succeeded" and first["revision"] == 1
    assert first["dashboard_id"] == dashboard_id and first["dashboard_revision_id"]
    titles = [s["title"] for s in first["spec"]["sections"]]
    assert "Collections" in titles and "Invalid" not in titles
    assert any("Cash by vendor" in n for n in first["notes"])
    assert any(n.startswith("Left out: Headcount by department")
               and "exploratory route" in n for n in first["notes"])
    assert first["rendered"]["filters"]["business"] == "Development"
    assert first["narrative"]["headline"] == first["title"]
    chart = first["rendered"]["sections"][1]["charts"][0]
    assert chart["request"] and chart["spec"]

    second = run(client, client.post(f"{P}/dashboards/{dashboard_id}/revisions",
                                     json={"instruction": "Drop ageing"}))
    assert second["revision"] == 2
    assert "Ageing" not in [s["title"] for s in second["spec"]["sections"]]
    assert second["rendered"]["filters"]["business"] == "Development"  # kept from revision 1
    detail = client.get(f"{P}/dashboards/{dashboard_id}").json()
    assert [t["instruction"] for t in detail["turns"]] == [
        "Receivables by project, and add collections against plan by month", "Drop ageing"]
    assert detail["latest_revision"]["revision"] == 2
    assert detail["latest_job"]["status"] == "succeeded"
    history = client.get(f"{P}/dashboards/{dashboard_id}/revisions").json()["revisions"]
    assert [r["revision"] for r in history] == [1, 2]

    # A saved dashboard draws again on the current load.
    client.post(f"{P}/loads/{loads[2]['id']}/activate", headers=SOURCES)
    now = client.get(f"{P}/dashboards/{dashboard_id}/render").json()
    assert now["dashboard"]["provenance"]["as_of"] == "2026-11-17"
    assert now["revision"]["revision"] == 2
    assert tiles(now["dashboard"])["AR_OPEN"] != tiles(second["rendered"])["AR_OPEN"]
    earlier = client.get(f"{P}/dashboards/{dashboard_id}/render",
                         params={"revision_id": history[0]["id"], "business": "Hospitality"})
    assert earlier.json()["revision"]["revision"] == 1
    assert earlier.json()["dashboard"]["filters"]["business"] == "Hospitality"

    assert client.patch(f"{P}/dashboards/{dashboard_id}",
                        json={"saved": True, "title": "Development receivables"}).status_code == 200
    third = run(client, client.post(f"{P}/dashboards/{dashboard_id}/revisions",
                                    json={"instruction": "Add collections again"}))
    listed = client.get(P + "/dashboards").json()["dashboards"]
    mine = next(d for d in listed if str(d["id"]) == dashboard_id)
    assert mine["saved"] and mine["title"] == "Development receivables"  # a chosen title stays
    assert mine["revision"] == third["revision"] == 3

    other = as_persona("finance_manager")
    assert all(str(d["id"]) != dashboard_id
               for d in client.get(P + "/dashboards", headers=other).json()["dashboards"])
    assert client.get(f"{P}/dashboards/{dashboard_id}", headers=other).status_code == 404
    client.patch(f"{P}/dashboards/{dashboard_id}", json={"is_template": True})
    shared = client.get(P + "/dashboards", headers=other).json()["dashboards"]
    assert any(str(d["id"]) == dashboard_id and d["is_template"] for d in shared)
    assert client.patch(f"{P}/dashboards/{dashboard_id}", json={"title": "Mine"},
                        headers=other).status_code == 403
    copied = run(client, client.post(P + "/dashboards", headers=other, json={
        "instruction": "Start from the shared one", "template_id": dashboard_id}))
    assert copied["status"] == "succeeded" and copied["dashboard_id"] != dashboard_id

    for fmt, content_type, magic in (
            ("pdf", "application/pdf", b"%PDF"),
            ("xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
             b"PK")):
        exported = run(client, client.post(f"{P}/dashboards/{dashboard_id}/exports",
                                           json={"format": fmt}))
        response = client.get(exported["download_url"])
        assert response.status_code == 200 and response.content.startswith(magic)
        assert response.headers["content-type"].startswith(content_type)
        assert response.headers["content-disposition"].endswith(f'.{fmt}"')
    book = load_workbook(BytesIO(response.content))
    assert book.sheetnames[0] == "About" and book.sheetnames[1] == "Figures"
    about = {row[0]: row[1] for row in book["About"].iter_rows(min_row=2, values_only=True)}
    assert about["Sample data"] and about["Load"] == "17 November 2026"
    figures = list(book["Figures"].iter_rows(min_row=3, values_only=True))
    assert figures and all(isinstance(row[1], (int, float)) for row in figures if row[1])
    assert client.get(exported["download_url"], headers=other).status_code == 404


def test_standard_view_exports_respect_persona_access(client):
    hospitality = as_persona("hospitality_head")
    exported = run(client, client.post(P + "/dashboards/standard/overview/exports",
                                       json={"format": "xlsx"}, headers=hospitality))
    response = client.get(exported["download_url"], headers=hospitality)
    book = load_workbook(BytesIO(response.content))
    sheet = next(book[name] for name in book.sheetnames if name.startswith("Net result"))
    businesses = {row[0] for row in sheet.iter_rows(min_row=3, values_only=True)}
    assert businesses == {"Hospitality"}
    assert client.post(P + "/dashboards/standard/nothing/exports",
                       json={"format": "pdf"}).status_code == 404
    pdf = run(client, client.post(P + "/dashboards/standard/cash_flow/exports",
                                  json={"format": "pdf", "filters": {"period": "this_quarter"}}))
    assert client.get(pdf["download_url"]).content.startswith(b"%PDF")


def test_instruction_outside_the_catalogue_asks_for_another(client):
    model = FakeModels()
    result = run(client, client.post(P + "/dashboards", json={
        "instruction": "Show nothing but headcount"}), model)
    assert result["status"] == "needs_clarification"
    assert 2 <= len(result["options"]) <= 4 and result["clarification"]
    assert model.calls == 2  # one generation, one repair
    repaired = run(client, client.post(P + "/dashboards", json={
        "instruction": "A repairable instruction"}), FakeModels())
    assert repaired["status"] == "succeeded" and repaired["revision"] == 1


def test_one_tile_or_chart_is_edited_directly(client):
    accepted = client.post(P + "/dashboards", json={"instruction": "Receivables by project",
                                                    "template_id": "receivables"})
    dashboard_id = accepted.json()["resources"]["dashboard_id"]
    first = run(client, accepted)
    sections = first["spec"]["sections"]
    s = next(i for i, section in enumerate(sections) if len(section.get("tiles", [])) > 1)
    c = next(i for i, section in enumerate(sections) if section.get("charts"))
    ref = {"section": s, "kind": "tile", "index": 0}
    edits = f"{P}/dashboards/{dashboard_id}/edits"
    tile = dict(sections[s]["tiles"][0], label="Open receivables", period="this_quarter")

    made = client.post(edits, json={"revision_id": first["dashboard_revision_id"],
                                    "element": ref, "action": "update", "tile": tile})
    assert made.status_code == 201, made.text
    assert made.json()["revision"] == 2
    assert made.json()["instruction"] == "Edited the tile “Open receivables”"
    drawn = client.get(f"{P}/dashboards/{dashboard_id}/render").json()
    assert drawn["dashboard"]["sections"][s]["tiles"][0]["label"] == "Open receivables"
    assert drawn["revision"]["notes"] == first["notes"]  # what was left out still is

    stale = client.post(edits, json={"revision_id": first["dashboard_revision_id"],
                                     "element": ref, "action": "remove"})
    assert stale.status_code == 409 and stale.json()["error"]["code"] == "revision_conflict"
    second = made.json()["revision_id"]
    refused = client.post(edits, json={"revision_id": second, "element": ref, "action": "update",
                                       "tile": dict(tile, measure="HEADCOUNT")})
    assert refused.status_code == 422
    assert refused.json()["error"]["message"] == (
        "This tile cannot be drawn: HEADCOUNT is not in the KPI catalogue.")
    chart = dict(sections[c]["charts"][0], measures=["HEADCOUNT"])
    assert client.post(edits, json={"revision_id": second, "action": "update", "chart": chart,
                                    "element": {"section": c, "kind": "chart", "index": 0}}
                       ).json()["error"]["code"] == "invalid_element"
    assert client.post(edits, json={"revision_id": second, "element": ref,
                                    "action": "move_earlier"}).status_code == 422

    moved = client.post(edits, json={"revision_id": second, "element": ref,
                                     "action": "move_later"}).json()
    order = [t["measure"] for t in client.get(f"{P}/dashboards/{dashboard_id}").json()
             ["latest_revision"]["spec"]["sections"][s]["tiles"]]
    assert order[1] == tile["measure"] and moved["instruction"].endswith("later")
    removed = client.post(edits, json={"revision_id": moved["revision_id"], "action": "remove",
                                       "element": {"section": s, "kind": "tile", "index": 1}})
    assert removed.json()["instruction"] == "Removed the tile “Open receivables”"
    history = client.get(f"{P}/dashboards/{dashboard_id}/revisions").json()["revisions"]
    assert [r["revision"] for r in history] == [1, 2, 3, 4]
    assert client.post(edits, headers=as_persona("collections_lead"), json={
        "revision_id": removed.json()["revision_id"], "element": ref,
        "action": "remove"}).status_code in (403, 404)


def test_studio_requests_are_checked_and_serialised(client):
    assert client.post(P + "/dashboards", json={"instruction": "x",
                                                  "template_id": "nope"}).status_code == 404
    accepted = client.post(P + "/dashboards", json={"instruction": "Receivables"},
                           headers={"Idempotency-Key": "studio-one"})
    again = client.post(P + "/dashboards", json={"instruction": "Receivables"},
                        headers={"Idempotency-Key": "studio-one"})
    assert again.json() == accepted.json()
    dashboard_id = accepted.json()["resources"]["dashboard_id"]
    busy = client.post(f"{P}/dashboards/{dashboard_id}/revisions", json={"instruction": "More"})
    assert busy.status_code == 409
    assert client.delete(f"{P}/dashboards/{dashboard_id}").status_code == 409
    run(client, accepted)
    assert client.get(f"{P}/dashboards/templates").status_code == 200  # core's route still wins
    assert client.delete(f"{P}/dashboards/{dashboard_id}").status_code == 204
    assert client.get(f"{P}/dashboards/{dashboard_id}").status_code == 404


def test_library_templates_open_as_dashboards_without_a_model(client):
    library = client.get(P + "/dashboards/library").json()
    templates = {t["id"]: t for t in library["templates"]}
    assert {"overview", "receivables"} <= set(templates)  # the standard views
    finance = [t for t in library["templates"] if t["source"] == "library"]
    assert finance and all(t["category_label"] and t["tiles"] + t["charts"] for t in finance)
    assert sum(c["count"] for c in library["categories"]) == len(library["templates"])
    first = finance[0]
    preview = client.get(f"{P}/dashboards/standard/{first['id']}")
    assert preview.status_code == 200 and preview.json()["title"] == first["title"]

    model = FakeModels()
    made = client.post(P + "/dashboards/from-template",
                       json={"template_id": first["id"], "filters": {"business": "Development"}})
    assert made.status_code == 201, made.text
    assert model.calls == 0
    dashboard_id = made.json()["dashboard_id"]
    detail = client.get(f"{P}/dashboards/{dashboard_id}").json()
    assert detail["title"] == first["title"] and detail["turns"] == []
    assert detail["latest_revision"]["instruction"] == f"From the template “{first['title']}”"
    assert detail["latest_revision"]["filters"] == {"business": "Development"}
    drawn = client.get(f"{P}/dashboards/{dashboard_id}/render").json()["dashboard"]
    assert len(drawn["sections"]) == len(preview.json()["sections"])

    client.patch(f"{P}/dashboards/{dashboard_id}", json={"is_template": True})
    saved = client.get(P + "/dashboards/library").json()["saved"]
    assert [s for s in saved if s["id"] == dashboard_id][0]["mine"] is True
    copy = client.post(P + "/dashboards/from-template",
                       json={"template_id": dashboard_id, "title": "My copy"},
                       headers=as_persona("finance_manager"))
    assert copy.status_code == 201
    assert client.get(f"{P}/dashboards/{copy.json()['dashboard_id']}",
                      headers=as_persona("finance_manager")).json()["title"] == "My copy"
    assert client.post(P + "/dashboards/from-template",
                       json={"template_id": "nope"}).status_code == 404
