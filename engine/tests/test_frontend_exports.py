"""Exports reuse saved server evidence, need no model, and read the way finance reads."""

import os
import re
from io import BytesIO
from pathlib import Path
from uuid import uuid4

from openpyxl import load_workbook

from app.db import publication
from app.jobs import claim, get_job
from app.worker import handle
from tests.fakes import FakeModels

P = "/api/v1"


def report_with_revision(client, question="Collections review"):
    accepted = client.post(P + "/reports", json={"question": question}).json()
    handle(claim(), FakeModels())
    identifier = accepted["resources"]["report_id"]
    return identifier, client.get(f"{P}/reports/{identifier}").json()["latest_revision"]


def capture(monkeypatch):
    seen = []

    def render(spec, export_id, lease_token, fmt="pdf"):
        seen.append((spec, fmt))
        return {"status": "succeeded", "export_id": str(export_id),
                "relative_path": f"{export_id}/report.{fmt}", "sha256": "test-renderer",
                "download_url": f"/api/v1/exports/{export_id}/download",
                "provenance": spec["provenance"]}

    monkeypatch.setattr("app.reports.render_export", render)
    return seen


def test_revision_history_and_selected_revision_export(client, monkeypatch):
    identifier, first = report_with_revision(client)
    client.post(f"{P}/reports/{identifier}/revisions", json={"question": "Only Development"})
    handle(claim(), FakeModels())
    history = client.get(f"{P}/reports/{identifier}/revisions").json()["revisions"]
    assert [r["revision"] for r in history] == [1, 2]
    selected = client.get(f"{P}/reports/{identifier}/revisions/{first['id']}")
    assert selected.status_code == 200 and selected.json()["spec"] == first["spec"]
    seen = capture(monkeypatch)
    accepted = client.post(f"{P}/reports/{identifier}/exports",
                           json={"revision_id": first["id"], "format": "xlsx"}).json()
    model = FakeModels()
    handle(claim(), model)
    job = get_job(accepted["job_id"])
    assert job["status"] == "succeeded" and model.calls == 0
    assert seen[0] == (first["spec"], "xlsx")
    assert str(job["publication_id"]) == first["publication_id"]


def test_revision_cannot_be_exported_under_another_report(client):
    first, revision = report_with_revision(client)
    second, _ = report_with_revision(client)
    assert client.get(f"{P}/reports/{second}/revisions/{revision['id']}").status_code == 404
    assert client.post(f"{P}/reports/{second}/exports",
                       json={"revision_id": revision["id"]}).status_code == 404
    assert client.get(f"{P}/reports/{first}/revisions/{uuid4()}").status_code == 404
    assert client.post(f"{P}/reports/{first}/exports", json={"format": "docx"}).status_code == 422


def test_brief_export_uses_saved_revision_without_model(client, monkeypatch):
    client.post(P + "/briefs/daily", json={"regenerate": False})
    handle(claim(), FakeModels())
    brief = client.get(P + "/briefs/today").json()
    seen = capture(monkeypatch)
    accepted = client.post(f"{P}/briefs/{brief['id']}/exports", json={"format": "pdf"}).json()
    model = FakeModels()
    handle(claim(), model)
    spec, fmt = seen[0]
    assert model.calls == 0 and fmt == "pdf"
    assert spec["cards"] == brief["content"]["cards"]
    assert spec["narrative"] == brief["content"]["narrative"]
    assert spec["title"].startswith("Finance brief")
    assert get_job(accepted["job_id"])["status"] == "succeeded"
    assert client.post(f"{P}/briefs/{uuid4()}/exports", json={}).status_code == 404


def test_standard_view_export_is_captured_once(client, monkeypatch):
    from app.db import one

    body = {"format": "pdf", "filters": {"business": "Development"}}
    headers = {"Idempotency-Key": "filtered-view"}
    first = client.post(P + "/dashboards/standard/receivables/exports", json=body,
                        headers=headers)
    count = one("SELECT COUNT(*) AS n FROM ops.queries")["n"]
    second = client.post(P + "/dashboards/standard/receivables/exports", json=body,
                         headers=headers)
    assert first.json() == second.json()
    assert one("SELECT COUNT(*) AS n FROM ops.queries")["n"] == count
    seen = capture(monkeypatch)
    model = FakeModels()
    handle(claim(), model)
    spec, _ = seen[0]
    assert spec["id"] == "receivables" and model.calls == 0
    assert spec["provenance"]["filters"]["business"] == "Development"
    assert spec["provenance"]["publication_id"] == str(publication()["id"])
    assert client.post(P + "/dashboards/default/exports", json=body).status_code == 422  # not a dashboard id
    body["cards"] = [{"value": 999}]
    assert client.post(P + "/dashboards/standard/receivables/exports",
                       json=body).status_code == 422


def test_actual_renderers_for_brief_report_and_view(client):
    """Every model output here is an explicit test double in the disposable database."""
    identifier, revision = report_with_revision(client)
    client.post(P + "/briefs/daily", json={"regenerate": False})
    handle(claim(), FakeModels())
    brief = client.get(P + "/briefs/today").json()
    cases = [
        ("report", f"{P}/reports/{identifier}/exports", {"revision_id": revision["id"]}),
        ("brief", f"{P}/briefs/{brief['id']}/exports", {}),
        ("cash_flow", f"{P}/dashboards/standard/cash_flow/exports", {}),
        ("brief", f"{P}/briefs/{brief['id']}/exports", {"format": "xlsx"}),
    ]
    for name, path, body in cases:
        accepted = client.post(path, json=body).json()
        model = FakeModels()
        handle(claim(), model)
        job = get_job(accepted["job_id"])
        assert job["status"] == "succeeded", job["error"]
        assert model.calls == 0
        response = client.get(job["result"]["download_url"])
        assert response.status_code == 200 and len(response.content) > 5000
        if body.get("format") == "xlsx":
            book = load_workbook(BytesIO(response.content))
            assert book.sheetnames[:2] == ["About", "Figures"]
            assert len(book.sheetnames) == 2 + len(brief["content"]["charts"])
            continue
        assert response.content.startswith(b"%PDF")
        if folder := os.environ.get("SYNCRA_EXPORT_REVIEW_DIR"):
            target = Path(folder)
            target.mkdir(parents=True, exist_ok=True)
            (target / f"{name}-test-evidence.pdf").write_bytes(response.content)


def test_pdf_html_uses_finance_formats_and_branding():
    from app.reports import render_html

    spec = {
        "title": "Receivables", "route_label": "Composed from catalogue measures",
        "signoff": {"label": "Reconciled, awaiting finance sign-off"},
        "provenance": {"as_of": "2026-11-17", "load_label": "17 November 2026", "sample": True,
                       "filters": {"business": "Development"}},
        "cards": [{"label": "Receivables outstanding", "value": "7204551.10", "unit": "AED",
                   "format": "money", "signoff": {"label": "Reconciled"},
                   "compare": {"label": "load of 10 Nov", "value": "7000000", "delta": "204551.1",
                               "delta_pct": 2.9}}],
        "charts": [{"title": "By month", "kind": "combo", "x": "month",
                    "y": ["collections_actual", "collections_vs_plan"],
                    "line": ["collections_vs_plan"],
                    "data": {"columns": ["month", "collections_actual", "collections_vs_plan"],
                             "column_metadata": {
                                 "month": {"format": "date", "dimension": "month",
                                           "label": "Month"},
                                 "collections_actual": {"format": "money", "unit": "AED",
                                                        "numeric": True, "label": "Collected"},
                                 "collections_vs_plan": {"format": "percent", "unit": "%",
                                                         "numeric": True,
                                                         "label": "Against plan"}},
                             "rows": [{"month": "2026-10-01", "collections_actual": "1234567.8",
                                       "collections_vs_plan": "91.73"}]}}],
    }
    html = render_html(spec)
    for text in ("TREPPAN FINANCE", "on Syncra OS", "Sample data", "As of 17 Nov 2026",
                 "AED 7,204,551", "AED 1,234,568", "91.7%", "Oct 2026",
                 "Against the load of 10 Nov: AED 204,551 (+2.9%)", "Collected"):
        assert text in html, text
    assert "TRACON" not in html and not re.search(r"\borders?\b|\bbuyers?\b", html.lower())
