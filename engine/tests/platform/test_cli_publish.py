"""A load published from the command line is in the audit, like one published by a connector."""

from app import cli
from app.db import all_rows


def test_only_a_newly_imported_load_is_audited(client, loads, monkeypatch):
    new, old = loads[-1], loads[0]

    def batch(load, imported):
        return {"id": load["batch_id"], "as_of": load["as_of"], "label": "L", "imported": imported, "quality": {}}

    monkeypatch.setattr(cli, "import_data", lambda: [batch(old, False), batch(new, True)])
    monkeypatch.setattr(cli, "publish_context", lambda batch_id: {
        "publication_id": str(next(x["id"] for x in loads if x["batch_id"] == batch_id))})
    before = {r["id"] for r in all_rows("SELECT id FROM di.audit")}
    cli.publish_all()
    added = [r for r in all_rows("SELECT * FROM di.audit") if r["id"] not in before]
    assert [(r["action"], r["object_id"]) for r in added] == [("load.published", str(new["id"]))]
