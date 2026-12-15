"""Evidence packs: a PDF of a case, a figure, a tracked task or a room's decision, for the person who asked.

A pack is an export. It is made in the worker as that person, reads every figure at the export level, and says "Outside
your export access" where that stops them. Records of Brain are named only when Brain opens them to that person, and
the rest are a number. It is checked again at each download: somebody whose access shrank does not get the file."""

from __future__ import annotations

import json
import logging
from collections.abc import Iterable, Mapping
from datetime import date
from pathlib import Path

from sqlalchemy import text

from app.claims import meta_of
from app.config import settings
from app.dashboards import provenance
from app.db import all_rows, engine, one
from app.errors import ServiceError
from app.jobs import submit
from app.modules.access import service as access
from app.modules.figures import service as figures
from app.modules.figures.domains import at_level, domains_of_measures, rows_open
from app.modules.tasks import reading
from app.modules.tasks import service as tasks
from app.platform import audit, results
from app.platform.actor import (
    Actor,
    acting_as,
    current_actor,
    grants_setting,
)
from app.platform.errors import DataError
from app.platform.job_kinds import register_job
from app.platform.people import actor_for_person
from app.reports import CLOSED, covers_text, render_pdf

from . import board, cases, context, descriptions
from .checking import name_of
from .verdicts import WORDS

logger = logging.getLogger(__name__)
JOB = "evidence_pack"
FAILED = "The pack could not be made. Ask for it again."
NAMES = {"case": "Evidence_case", "figure": "Evidence_figure", "task": "Evidence_task", "decision": "Evidence_decision"}
DECISIONS = {"accept": "Accepted on the evidence", "wait": "Waiting for the figure", "more": "More evidence asked for",
             "correct": "Correction asked for", "confirm": "Confirmation asked for", "reopen": "Asked to reopen the task",
             "override": "Accepted, with a reason"}
SIDE = {"for": "For", "against": "Against"}
RECORD = {"mail": "Mail", "document": "Document", "meeting": "Meeting", "whatsapp": "WhatsApp", "figure": "Figure",
          "bank": "Bank line", "ledger": "Ledger", "task": "Task"}


# -- what goes in ---------------------------------------------------------------------------------------
def exports(actor: Actor, kpi: str, rows) -> bool:
    """Whether the person may export a figure over all of its rows."""
    return results.row_visible(stamp_of(kpi, rows), actor, minimum="export")


def stamp_of(kpi: str, rows) -> dict:
    """What a figure rests on, as it is stored and checked again at a download."""
    return {"computed_scope": grants_setting(rows), "computed_reads": dict.fromkeys(domains_of_measures([kpi]), grants_setting(rows))}


def hidden_line(count: int, read: bool = True) -> list[str]:
    if not read:
        return ["Records in mail, documents, meetings and WhatsApp could not be read when this pack was made."]
    return [f"{count} more {'item is' if count == 1 else 'items are'} outside what you may open."] if count else []


def table(title: str, columns: Mapping[str, str], rows: list[dict], note: str | None = None) -> dict:
    return {"title": title, "kind": "table", "x": None, "y": [], "note": note, "data": {
        "columns": list(columns), "rows": rows, "truncated": False,
        "column_metadata": {k: {"label": v, "format": "text"} for k, v in columns.items()}}}


def with_rows(sections: list[dict]) -> list[dict]:
    """An empty table would be printed as a search that failed: its section says there is nothing instead."""
    for section in sections:
        kept = [c for c in section["charts"] if c["data"]["rows"]]
        if section["charts"] and not kept and not section["tiles"]:
            section["description"] = section.get("nothing") or "None."
        section["charts"] = kept
    return sections


def day(value) -> str:
    return f"{value:%-d %b %Y}" if value else ""


def person(id_: str | None) -> str:
    return (access.stored_name(id_).get("name") or name_of(id_) or id_) if id_ else ""


def keep(spec: dict, row: Mapping | None = None, refs: Iterable[Mapping] = (), queries: Iterable[Mapping] = ()) -> dict:
    """The spec with what it rests on, for the check at each download."""
    spec["sections"] = with_rows(spec["sections"])
    spec["scope"] = row["computed_scope"] if row else "[]"
    spec["reads"] = row["computed_reads"] if row else {}
    spec["refs"], spec["queries"] = list(refs), [q for q in queries if q]
    return spec


def of_case(actor: Actor, case_id: str) -> dict:
    row = cases.fetch(actor, case_id)
    if row["state"] != "checked":
        raise DataError("invalid", "The case has no verdict yet.")
    shown = cases.present(actor, row, minimum="export")
    opens = results.row_visible(row, actor, minimum="export")
    sections = [{"title": "What was checked", "tiles": [], "charts": [table(
        "Each check and its verdict", {"verdict": "Verdict", "text": "What was checked"},
        [{"verdict": WORDS[a["verdict"]], "text": a["text"]} for a in shown["assertions"]])]}]
    read = not shown.get("recordsUnread")
    sections.append({"title": "Sources", "tiles": [], "nothing": "No source was found that this pack may show.", "description": "Records of Brain were matched by their words and "
                     "dates. Open them to read what they say." if any(a.get("matched") for a in shown["artifacts"]) else None,
                     "charts": [table("For and against", {"kind": "Kind", "title": "Source", "where": "Where", "side": "Side"},
                                      [{"kind": RECORD[a["kind"]], "title": a["title"], "where": a["where"],
                                        "side": SIDE[a["side"]]} for a in shown["artifacts"]])]})
    paragraphs = [shown["summary"], *([shown["note"]] if shown.get("note") else []),
                  *([shown["explanation"]] if shown.get("explanation") else [])]
    if decision := shown.get("decision"):
        at = str(decision["at"])[:10]
        paragraphs.append(f"{DECISIONS[decision['what']]}, by {person(decision['by'])} on {at}."
                          + (f" Reason: {decision['reason']}" if decision.get("reason") else ""))
    else:
        paragraphs.append(f"Not decided yet. {person(row['reviewer'])} reviews it.")
    kind = "Claim check" if row["kind"] == "claim" else "Task marked done"
    return keep({"title": "Evidence pack", "description": f"{kind}, checked on {day(row['checked_at'])}.",
                 "narrative": {"headline": f"{WORDS[row['verdict']]}: {shown['subject']}", "paragraphs": paragraphs},
                 "sections": sections, "notes": hidden_line(shown["hiddenCount"], read),
                 "publication": row["publication_id"]},
                row if opens and (row["kpi"] or row["kind"] == "claim") else None,
                [{"kind": a["kind"], "id": a["id"]} for a in opened(actor, row)], [row["query"]])


def opened(actor: Actor, row: Mapping) -> list[dict]:
    return [{"kind": i.kind, "id": i.id} for i in context.read_as(actor, row["query"], row["refs"]).items]


def of_figure(actor: Actor, kpi: str, slice_: str | None) -> dict:
    pub = figures.active_load()
    name, rows = stands_on(actor, pub, kpi, slice_)
    with at_level("export"):
        fig = figures.figure(actor, kpi, name)
    measure = figures._model(pub).measures[kpi]
    # A file is passed on: "Group" in it must never stand over one company's figure.
    where = ", ".join(fig["within"]) if fig.get("within") else name
    around = context.for_figure(actor, kpi, name)
    charts = [table("Meetings, mail, WhatsApp, documents and tasks", {"kind": "Kind", "title": "Title", "date": "Date"},
                    [{"kind": RECORD[i["kind"]], "title": i["title"], "date": day(i.get("at"))} for i in around["items"]])]
    shown = [(row["id"], present) for row in on_figure(actor, kpi, name) if (present := brief(actor, row))]
    mine = [present for _, present in shown]
    if mine:
        charts.append(table("Evidence cases", {"verdict": "Verdict", "subject": "Case", "decision": "Decision"}, mine))
    unit = figures.unit_of(measure)
    tile = {"label": f"{measure['label']}, {where}", "value": fig["value"], **meta_of(figures._model(pub).measure_unit(kpi)),
            "signoff": {"label": (fig.get("state") or {}).get("label")} if isinstance(fig.get("state"), Mapping) else None}
    tile["unit"] = tile["unit"] or unit
    return keep({"title": f"Evidence pack: {measure['label']}", "description": f"{where}. {measure['definition']}",
                 "sections": [{"title": "The figure", "tiles": [tile], "charts": []},
                              {"title": "Around it", "tiles": [], "charts": charts,
                               "description": f"Found by words, projects and dates, {around['from']} to {around['to']}."}],
                 "notes": hidden_line(around["hiddenCount"], around["read"]), "publication": pub["id"]},
                stamp_of(kpi, rows),
                [{"kind": i["kind"], "id": i["id"]} for i in around["items"]] + [{"kind": "case", "id": i} for i, _ in shown],
                [{"from": around["from"], "to": around["to"]}])


def stands_on(actor: Actor, pub, kpi: str, slice_: str | None):
    """(the slice's name, the rows the figure is read on), refused unless the person may export it there."""
    if kpi not in figures._model(pub).measures:
        raise DataError("not_found", "That figure is not in the catalogue.")
    name, _, place = figures.locate(pub, slice_)
    rows = rows_open(actor, domains_of_measures([kpi]), "export") if place is None else (place,)
    if rows == () or not exports(actor, kpi, rows):
        raise DataError("out_of_scope", "Your access does not export this figure.")
    return name, rows


def on_figure(actor: Actor, kpi: str, name: str) -> list[dict]:
    """The newest cases on a figure, without the private claims this person may not read: those are not even counted."""
    return cases.readable(actor, all_rows(f"""{cases.JOINED} WHERE c.kpi=:k AND c.slice=:s AND c.deleted_at IS NULL
        AND c.state='checked' ORDER BY c.created_at DESC LIMIT 200""", {"k": kpi, "s": name}))[:20]


def brief(actor: Actor, row: Mapping) -> dict | None:
    try:
        shown = cases.present(actor, cases.fetch(actor, row["id"]), full=False, minimum="export")
    except DataError:
        return None
    decision = (shown.get("decision") or {}).get("what")
    return {"verdict": WORDS[shown["verdict"]], "subject": shown["subject"],
            "decision": DECISIONS[decision] if decision else "Not decided yet"}


def of_task(actor: Actor, task_id: str) -> dict:
    """A task tied to a figure: what it was when raised, what it is now, its target, how it is known to be done, and its cases."""
    from . import pages

    t = pages.fetch(actor, task_id)
    pub, link, stamp = figures.active_load(), t["link"], None
    sections = []
    if link:
        rows = reading.rows_of(pub, link)
        opens = exports(actor, link["kpi"], rows)
        model = figures._model(pub)
        meta = meta_of(model.measure_unit(link["kpi"]))
        now = tasks.values_now([link])[link["id"]] if opens else None
        label = f"{model.measures[link['kpi']]['label']}, {link['slice']}"
        values = (("when raised", link["raised_value"]), ("now", now), ("target", link["target"]))
        sections.append({"title": "The figure", "charts": [], "tiles": [
            {"label": f"{label}, {what}", "value": float(v) if opens and v is not None else None, "closed": not opens, **meta}
            for what, v in values]})
        if opens:
            stamp = stamp_of(link["kpi"], rows)
    d = descriptions.current(t)
    if d:
        rows = [{"what": "What to look for", "value": d["what"]},
                {"what": "Where", "value": "; ".join(p["label"] for p in d["places"])}]
        rows += [{"what": "By when", "value": day(d["by_when"])}] if d["by_when"] else []
        rows += [{"what": "Who can confirm", "value": person(d["confirm"])}] if d["confirm"] else []
        sections.append({"title": "How we will know it is done", "tiles": [], "charts": [
            table("The description", {"what": "Part", "value": "Description"}, rows)]})
    held = [b for row in all_rows("SELECT id FROM di.evidence_cases WHERE task_id=:t AND deleted_at IS NULL ORDER BY created_at",
                                  {"t": t["id"]}) if (b := brief(actor, row))]
    sections.append({"title": "Evidence", "tiles": [], "charts": [
        table("Cases on this task", {"verdict": "Verdict", "subject": "Case", "decision": "Decision"}, held)]})
    due = f" Due {day(t['due'])}." if t["due"] else ""
    return keep({"title": "Evidence pack", "description": f"{t['title']}. {t['place']}. Owner: {person(t['owner'])}.{due}",
                 "sections": sections, "notes": [], "publication": pub["id"]}, stamp)


def of_decision(actor: Actor, room_id: str) -> dict:
    """What a room decided, as rooms gives it to this person. Its words may state figures of any domain the members
    discussed, so those that hold one are left out unless this person exports all that the decision rests on."""
    from app.modules.rooms import service as rooms
    from app.platform.outbox import has_figure, without_figures

    held, about = rooms.decision_record(actor, room_id), rooms.ask_context(actor, room_id)
    d = held.get("decision")
    if not d:
        raise DataError("invalid", "The room has no decision on record.")
    pub = figures.active_load()
    name, _, place = figures.locate(pub, about["slice"])
    rows = "*" if place is None else (place,)
    # What the decision rests on, as rooms recorded it, with the room's own figure. Not recorded: its figures stay out.
    stamp = None if d.get("reads") is None else {
        "computed_scope": grants_setting(rows),
        "computed_reads": {**dict.fromkeys(domains_of_measures([about["kpi"]]), grants_setting(rows)), **d["reads"]}}
    opens = stamp is not None and results.row_visible(stamp, actor, minimum="export")

    def words(said: str | None) -> str:
        return said or "" if opens or not has_figure(said or "") else f"{without_figures(said)} ({CLOSED.lower()})"

    agreed = ", ".join(person(a) for a in d.get("agreed") or [])
    paragraphs = [words(d.get("text")) or CLOSED, f"Proposed by {person(d.get('by'))}."]
    paragraphs += [f"Agreed: {agreed}."] if agreed else []
    paragraphs += [f"{person(x['who'])} disagreed: {words(x.get('reason')) or CLOSED}" for x in d.get("disagreed") or []]
    raised = [{"title": words(t.get("title")), "owner": person(t.get("owner")), "state": str(t.get("state", "")).replace("_", " ")}
              for t in held.get("tasks") or d.get("tasks") or []]
    shown = [{"label": words(e.get("label"))} for e in d.get("evidence") or []]
    spec = keep({"title": "Evidence pack: a decision", "description": f"{figures._model(pub).measures[about['kpi']]['label']}, {name}.",
                 "narrative": {"headline": words(held["title"]), "paragraphs": paragraphs},
                 "sections": [{"title": "Behind the decision", "tiles": [], "charts": [
                     table("Its evidence", {"label": "Evidence"}, shown),
                     table("Tasks raised from it", {"title": "Task", "owner": "Owner", "state": "State"}, raised)]}],
                 "notes": [] if opens else [f"Figures in this decision: {CLOSED.lower()}."], "publication": pub["id"]},
                stamp if opens else None)
    return spec | {"room": room_id}


def spec_of(actor: Actor, about: Mapping) -> dict:
    kind = about["type"]
    if kind == "figure":
        return of_figure(actor, about["kpi"], about.get("slice"))
    return {"case": of_case, "task": of_task, "decision": of_decision}[kind](actor, about["id"])


# -- asking, making, fetching -----------------------------------------------------------------------------
def create(conn, actor: Actor, body: Mapping) -> dict:
    """Ask for a pack. Refused here, before any work, for what the person may not open or export."""
    about = {k: v for k, v in body.items() if v}
    if about["type"] == "figure":
        if not about.get("kpi"):
            raise DataError("invalid", "Say which figure.")
        stands_on(actor, figures.active_load(), about["kpi"], about.get("slice"))
    elif not about.get("id"):
        raise DataError("invalid", "Say what the pack is about.")
    else:
        spec_of(actor, about)
    id_ = conn.execute(text("INSERT INTO di.evidence_packs(person,about) VALUES(:p,CAST(:a AS jsonb)) RETURNING id::text"),
                       {"p": actor.id, "a": json.dumps(about, ensure_ascii=False)}).scalar_one()
    audit.record(conn, "evidence_pack.asked", "evidence_pack", id_,
                 after={k: about[k] for k in ("type", "id", "kpi", "slice") if k in about})
    return {"id": id_, "status": "working"}


def queue(pack_id: str) -> None:
    submit(JOB, {"pack": pack_id}, pack_id)


def mine(actor: Actor, pack_id: str) -> dict:
    row = one("SELECT * FROM di.evidence_packs WHERE id::text=:i AND person=:p", {"i": pack_id, "p": actor.id})
    if row is None:
        raise DataError("not_found", "No such pack.")
    return row


def pack(actor: Actor, pack_id: str) -> dict:
    row = mine(actor, pack_id)
    out = {"id": str(row["id"]), "status": row["status"], "createdAt": row["created_at"]}
    return out | ({"detail": row["detail"]} if row["detail"] else {})


def run(payload, pub, job, model, emit) -> dict:
    actor = current_actor()
    row = mine(actor, payload["pack"])
    emit("rendering_pdf")
    spec = spec_of(actor, row["about"])
    source = provenance(one_load(spec["publication"]))
    spec["provenance"] = source | ({"covers": part} if (part := covers_text(actor)) else {})
    made = render_pdf(spec, str(row["id"]), job["lease_token"])
    return {"pack": str(row["id"]), "relative_path": made["relative_path"], "scope": spec["scope"], "reads": spec["reads"],
            "refs": spec["refs"], "queries": spec["queries"]}


def one_load(publication_id) -> dict:
    from app.db import publication

    return publication(publication_id)


def persist(conn, job, result: dict) -> dict:
    reads = result["reads"]
    conn.execute(text("""UPDATE di.evidence_packs SET status='ready', relative_path=:f, refs=CAST(:r AS jsonb),
                            query=CAST(:q AS jsonb), computed_scope=:s, computed_reads=CAST(:c AS jsonb), finished_at=now()
                         WHERE id=:i AND status='working'"""),
                 {"i": result["pack"], "f": result["relative_path"], "r": json.dumps(result["refs"]),
                  "q": json.dumps(result["queries"]), "s": result["scope"],
                  "c": reads if isinstance(reads, str) else json.dumps(reads)})
    return {"pack": result["pack"]}


def still_open(opens: bool, read: bool) -> None:
    if not opens and not read:
        raise DataError("data_unavailable", "Brain did not answer, so the pack’s records could not be checked. Try again in a "
                                            "moment.")
    if not opens:
        raise DataError("out_of_scope", "The pack names a record you can no longer open. Ask for a new one.")


def still_there(actor: Actor, case_id: str) -> bool:
    try:
        return bool(cases.fetch(actor, case_id))
    except DataError:
        return False


def file(actor: Actor, pack_id: str) -> tuple[Path, str]:
    """(the file, its name), if everything in it is still open to the person who asked for it."""
    row = mine(actor, pack_id)
    if row["status"] != "ready":
        raise DataError("invalid", row["detail"] or "The pack is still being made.")
    results.require_visible(row, actor, minimum="export")
    about = row["about"]
    if about["type"] == "case":
        cases.fetch(actor, about["id"])
        found = context.read_as(actor, (row["query"] or [None])[0], row["refs"])
        still_open(found.hidden == 0, found.read)
    elif about["type"] == "figure":
        dates = tuple(date.fromisoformat(row["query"][0][k]) for k in ("from", "to"))
        now = context.for_figure(actor, about["kpi"], about.get("slice"), period=dates)
        held = {(i["kind"], i["id"]) for i in now["items"]}
        still_open(all((r["kind"], r["id"]) in held for r in row["refs"] if r["kind"] != "case"), now["read"])
        for r in row["refs"]:
            if r["kind"] == "case" and not still_there(actor, r["id"]):
                still_open(False, True)
    elif about["type"] in ("task", "decision"):
        spec_of(actor, about)
    root = settings().export_dir.resolve()
    path = (root / row["relative_path"]).resolve()
    if not path.is_relative_to(root) or not path.is_file():
        raise DataError("not_found", "The file is no longer kept. Ask for the pack again.")
    with engine().begin() as conn:
        audit.record(conn, "evidence_pack.downloaded", "evidence_pack", row["id"])
    return path, f"{NAMES[about['type']]}_{row['created_at']:%Y-%m-%d}.pdf"


def settle() -> None:
    """A pack whose job failed says so; one never queued is queued, as the person who asked."""
    for row in all_rows("""SELECT p.id::text AS id, p.person, j.status, j.error FROM di.evidence_packs p
                           LEFT JOIN ops.jobs j ON j.kind=:k AND j.payload->>'pack'=p.id::text
                           WHERE p.status='working' AND p.created_at < now() - interval '1 minute'""", {"k": JOB}):
        if row["status"] == "failed":
            refused = (row["error"] or {}).get("code") in ("out_of_scope", "not_found", "invalid")
            with engine().begin() as conn:
                conn.execute(text("UPDATE di.evidence_packs SET status='failed', detail=:d, finished_at=now() WHERE id=:i"),
                             {"i": row["id"], "d": row["error"]["message"] if refused else FAILED})
        elif row["status"] is None:
            try:
                with acting_as(actor_for_person(row["person"])):
                    queue(row["id"])
            except (ServiceError, DataError) as error:
                logger.info("pack_not_queued %s", getattr(error, "code", ""))


register_job(JOB, run, persist)
__all__ = ["board", "create", "file", "pack", "queue", "settle"]
