"""Evidence packs: a PDF of a case, a figure, a task or a decision, made as the person who asked and cut to what they
may export."""

import html
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

from sqlalchemy import text

from app.config import settings
from app.db import all_rows, engine, one
from tests.evidence.conftest import record
from tests.lens.conftest import COLLECTIONS, TOWER
from tests.test_lenses import drain

ENGINE = Path(__file__).resolve().parents[2]
SECRET = "Letter to the escrow bank"


def ask(ev, who, expect=202, **about):
    return ev.post(who, "/evidence-packs", about, expect=expect)


def words(ev, who, pack):
    answer = ev.ask(who, "GET", f"/evidence-packs/{pack}/download", expect=200)
    assert answer.headers["content-type"] == "application/pdf" and answer.content[:5] == b"%PDF-"
    if reader := shutil.which("pdftotext"):
        read = subprocess.run([reader, "-layout", "-", "-"], input=answer.content, capture_output=True, check=True).stdout.decode()
    else:                                                           # the page the PDF is printed from
        row = one("SELECT relative_path FROM di.evidence_packs WHERE id::text=:i", {"i": pack})
        page = (settings().export_dir / row["relative_path"]).with_suffix(".html").read_text(encoding="utf-8")
        read = html.unescape(re.sub(r"<style.*?</style>|<[^>]+>", " ", page, flags=re.S))
    return " ".join(read.split())


def finished(ev):
    """A task on collections, with mail only its owner may open, marked done and checked."""
    made = ev.raised(who="rania", evidence={"what": "The buyers paid their instalments", "draftedFrom": "figure",
                                            "where": [{"kind": "figure", "label": "The figure"}, {"kind": "mail", "label": "Mail"}]})
    ev.brain.context = [record("mail", "mail-1", "Instalments received from the buyers"), record("mail", "mail-2", SECRET, {"layla"})]
    ev.done(made["id"])
    return made["id"], ev.case_of("rania", made["id"])["id"]


def test_a_case_pack_opens_as_a_pdf_with_its_sources_and_counts_what_its_reader_cannot_open(ev):
    task, case = finished(ev)
    made = ask(ev, "rania", type="case", id=case)
    assert made["status"] == "working"
    ev.ask("rania", "GET", f"/evidence-packs/{made['id']}/download", expect=422)        # not made yet
    drain()
    assert ev.get("rania", f"/evidence-packs/{made['id']}")["status"] == "ready"
    pdf = words(ev, "rania", made["id"])
    for said in ("Contradicted", "Instalments received from the buyers", "target at least 90", "1 more item is outside what you may open",
                 "Rania Aziz reviews it"):
        assert said in pdf, said
    assert SECRET not in pdf and "mail-2" not in pdf
    ev.ask("layla", "GET", f"/evidence-packs/{made['id']}/download", expect=404)        # it belongs to who asked
    assert [e["action"] for e in all_rows("SELECT action FROM di.audit WHERE object_type='evidence_pack' ORDER BY at")] == [
        "evidence_pack.asked", "evidence_pack.downloaded"]


def test_somebody_who_may_view_and_not_export_gets_the_case_without_its_figures(ev):
    """Layla owns the task and sees its figure through it. Her file says it is outside her export access."""
    _, case = finished(ev)
    assert "target at least 90" in json.dumps(ev.get("layla", f"/cases/{case}"))
    made = ask(ev, "layla", type="case", id=case)["id"]
    drain()
    pdf = words(ev, "layla", made)
    assert "Outside your export access" in pdf and "target at least" not in pdf
    assert SECRET in pdf                                            # a record Brain opens to her


def test_a_pack_of_a_figure_needs_export_and_names_the_companies_it_covers(ev):
    ev.brain.context = [record("meeting", "mtg-1", "Collections review"), record("mail", "mail-2", SECRET, {"layla"})]
    made = ask(ev, "hana", type="figure", kpi=COLLECTIONS, slice=TOWER)["id"]
    drain()
    pdf = words(ev, "hana", made)
    assert "Collections review" in pdf and "Only Development" in pdf and SECRET not in pdf
    for who, about in (("layla", {"kpi": COLLECTIONS, "slice": TOWER}), ("hana", {"kpi": "FREE_CASH"}),
                       ("karim", {"kpi": COLLECTIONS, "slice": TOWER})):
        assert ask(ev, who, expect=403, type="figure", **about)["code"] == "out_of_scope"
    assert len(all_rows("SELECT id FROM di.evidence_packs")) == 1


def test_a_figure_cut_to_one_company_is_never_headed_group(ev):
    made = {who: ask(ev, who, type="figure", kpi="AR_OPEN")["id"] for who in ("hana", "rania")}
    drain()
    cut, whole = words(ev, "hana", made["hana"]), words(ev, "rania", made["rania"])
    assert "Receivables outstanding, Development" in cut and "Group" not in cut
    assert "Receivables outstanding, Group" in whole


def test_a_task_pack_shows_raised_now_and_target(ev):
    task, _ = finished(ev)
    made = ask(ev, "rania", type="task", id=task)["id"]
    drain()
    pdf = words(ev, "rania", made)
    assert "raised" in pdf and "90.0%" in pdf and "Layla Khoury" in pdf and "The buyers paid their instalments" in pdf and "Contradicted" in pdf
    hers = ask(ev, "layla", type="task", id=task)["id"]
    drain()
    cut = words(ev, "layla", hers)
    assert "Outside your export access" in cut and "90.0%" not in cut
    assert "No matching records for these filters" not in pdf + cut


def test_a_pack_is_checked_again_at_every_download(ev):
    _, case = finished(ev)
    made = ask(ev, "rania", type="case", id=case)["id"]
    drain()
    item, _ = ev.brain.context[0]
    ev.brain.context[0] = (item, {"layla"})                         # the mail is closed to her since
    assert ev.ask("rania", "GET", f"/evidence-packs/{made}/download", expect=403).json()["code"] == "out_of_scope"
    ev.brain.down = True
    assert ev.ask("rania", "GET", f"/evidence-packs/{made}/download", expect=503).json()["code"] == "data_unavailable"
    ev.brain.down, ev.brain.context[0] = False, (item, None)
    words(ev, "rania", made)
    with engine().begin() as conn:
        conn.execute(text("UPDATE di.evidence_packs SET person='karim' WHERE id::text=:i"), {"i": made})
    ev.ask("karim", "GET", f"/evidence-packs/{made}/download", expect=403)              # its figures are outside his export


def test_a_decision_pack_is_cut_to_what_its_reader_may_export(ev, monkeypatch):
    """The CFO exports the figures the decision rests on and gets its words. Layla may open the room and only view them."""
    from app.modules.rooms import service as rooms

    grants = '[{"business":"Development","projects":null}]'
    held = {"room": "room-1", "title": "Collections at Treppan Tower", "state": "decided", "decision": {
        "text": "Offer a plan to buyers above 90 days", "by": "hana", "agreed": ["layla"], "disagreed": [], "evidence": [],
        "reads": {"receivables": grants}}, "tasks": [{"title": "Call the buyers", "owner": "layla", "state": "raised"}]}
    monkeypatch.setattr(rooms, "decision_record", lambda actor, room: held)
    monkeypatch.setattr(rooms, "ask_context", lambda actor, room: {"id": room, "title": held["title"], "kpi": COLLECTIONS,
                                                                  "slice": TOWER})

    def read(who):
        made = ask(ev, who, type="decision", id="room-1")["id"]
        drain()
        return words(ev, who, made)

    full = read("rania")
    assert "Offer a plan to buyers above 90 days" in full and "Call the buyers" in full and grants not in full
    cut = read("layla")
    assert "90 days" not in cut and "outside your export access" in cut.lower()
    # A decision that rests on a figure she may only view, and one whose reads nobody recorded, stay closed to the CFO.
    for reads in ({"receivables": grants, "payables": "*"}, None):
        held["decision"]["reads"] = reads
        assert "90 days" not in read("rania")


def test_a_separate_worker_process_makes_the_same_cut_pack(ev):
    """The worker loads the modules itself. One that did not would see every person as having no access, or too much."""
    made = ask(ev, "hana", type="figure", kpi=COLLECTIONS, slice=TOWER)["id"]
    code = ("import app.worker as w\nfrom app.brain import set_brain\nfrom app.brain.stub import StubBrain\n"
            "from app.platform.people import set_people_source\nw.prepare()\nstub=StubBrain()\nset_brain(stub)\n"
            "set_people_source(lambda p: stub.positions(p))\nfrom app.jobs import claim\nfrom tests.fakes import FakeModels\n"
            "job=claim()\nw.handle(job, FakeModels())\nprint(job['kind'])")
    env = {**os.environ, "EXPORT_DIR": str(settings().export_dir), "BRAIN_INTEGRATION_URL": "http://brain.test/internal/data/v1",
           "BRAIN_SERVICE_TOKEN": "test-only"}
    done = subprocess.run([sys.executable, "-c", code], cwd=ENGINE, capture_output=True, text=True, timeout=120, env=env)
    assert done.returncode == 0, done.stderr[-2000:]
    assert done.stdout.strip().endswith("evidence_pack")
    row = one("SELECT status, computed_scope FROM di.evidence_packs WHERE id::text=:i", {"i": made})
    assert row["status"] == "ready" and "Development" in row["computed_scope"]
    assert "Only Development" in words(ev, "hana", made)
