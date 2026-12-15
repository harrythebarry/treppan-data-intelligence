"""Ask: one question, one card. Code first, a model only for what code cannot place.

1. `match` reads the question. When it names one KPI, a place and a period, the figures service computes it as the asker:
   that is the certified answer, and no model is called even where one is set up.
2. What code cannot place goes to the engine's planner (app/workflows.run_analysis) as a durable job, where a model is
   set up, allowed for this data (egress) and not switched off. The card comes back Composed or Exploratory.
3. Otherwise the question is sent back with the reason and questions this person can ask. Nothing is guessed.

For other modules (harness/memory/ask-api.md): `card_for_room`, `answer`, `ask`, `suggestions`, `tiles_from_sentence`,
`board_from_sentence`.
"""

from __future__ import annotations

import json
import re
import time
from collections.abc import Mapping

from sqlalchemy import text

from app import db
from app.capabilities import capability_boundary
from app.domain import model_for
from app.errors import ServiceError
from app.jobs import submit
from app.modules.access import service as access
from app.modules.figures import service as figures
from app.modules.figures.domains import (
    domain_of,
    domains_of_measures,
    opens_whole,
    rows_open,
    sees_measure,
)
from app.platform import audit, results
from app.platform.actor import Actor, acting_as, grants_setting
from app.platform.errors import DataError
from app.platform.job_kinds import register_job
from app.semantic_model import is_period, measure_states
from app.workflows import DESTRUCTIVE, GREETING, run_analysis

from . import cards, egress
from .match import Found, Missed, fitting, match, names, near, tokens

KIND = "ask_answer"
USUAL = ("COLLECTIONS_VS_PLAN", "FREE_CASH", "AR_OVERDUE", "NET_RESULT", "AP_OVERDUE", "BUDGET_VARIANCE", "CASH_BALANCE",
         "DSO", "VAT_NET")
COULD_NOT = "An answer could not be checked against the data, so none is shown. Ask for a figure by its name."
MODEL_DOWN = "Only named figures can be answered right now. Ask for one by its name."


# -- what a question may name ------------------------------------------------------------------------
def _places(pub) -> list[str]:
    org = figures.organisation(pub)
    return list(dict.fromkeys([*org["businesses"], *(e["entity_name"] for e in org["entities"]),
                               *(p["project_name"] for p in org["projects"])]))


def _asks(actor: Actor, measures, ids, limit: int) -> list[str]:
    """Questions this person gets an answer to: these KPIs in order, then the figures of their own tasks. Whoever sees
    no figure may still ask what one means."""
    table = names(measures)
    out = [table[i].ask for i in dict.fromkeys(ids) if i in table and sees_measure(actor, i)]
    for t in [] if len(out) >= limit else access.tracked(actor):
        if t["kpi"] in table and figures.sees(actor, t["kpi"], t["slice"]):
            out.append(f"What is {measures[t['kpi']]['label']} for {'the group' if t['slice'] == figures.GROUP else t['slice']}?")
    return list(dict.fromkeys(out))[:limit] or [f"What does {measures[i]['label']} mean?" for i in USUAL if i in table][:3]


def lazy(path: str, name: str):
    """A function of a module that may not be there yet."""
    import importlib

    try:
        return getattr(importlib.import_module(path), name, None)
    except ModuleNotFoundError as error:
        if error.name and path.startswith(error.name):
            return None
        raise


def _about_widget(actor: Actor, widget_id: str) -> Found | None:
    w = figures.widget(actor, widget_id)
    measures = figures.widget_measures(w)
    if len(measures) != 1:
        return Found(measures[0])
    request, element = w.get("request") or {}, (w.get("spec") or {}).get("element") or {}
    if element.get("filters"):
        return None                     # a figure with a filter of its own is not the KPI itself
    return Found(measures[0], request.get("slice") or "Group", element.get("period"))


def about(actor: Actor, context: Mapping | None) -> Found | None:
    """What the page shows: a widget's, a room's or a case's figure, with the page's own filters. A page the person may
    not open, or that is gone, lends nothing."""
    context = {k: v for k, v in (context or {}).items() if v}
    found = None
    try:
        if context.get("widget"):
            found = _about_widget(actor, context["widget"])
        elif context.get("room") and (of_room := lazy("app.modules.rooms.service", "ask_context")):
            room = of_room(actor, context["room"])
            found = Found(room.get("kpi") or "", room.get("slice") or "Group")
        elif context.get("case") and (of_case := lazy("app.modules.evidence.service", "case")):
            case = of_case(actor, context["case"])
            found = Found(case.get("kpi") or "", case.get("slice") or "Group")
    except DataError:
        found = None
    page = {k: v for k, v in (context.get("filters") or {}).items() if v and v != "All"}
    place, period = page.get("project") or page.get("company"), page.get("period")
    if place:
        try:
            place, _, _ = figures.locate(figures.active_load(), place)
        except DataError:
            place = None                # a name the data does not know lends nothing
    period = period if period and is_period(period) else None
    if place or period:
        found = found or Found("")
        found = Found(found.kpi, place if place and found.slice == "Group" else found.slice, period or found.period)
    return found


# -- saying no -----------------------------------------------------------------------------------------
def _refusal(detail: str, options: list[str], code: str = "invalid") -> DataError:
    return DataError(code, detail, current={"options": options})


def _why_not(missed: Missed, measures) -> str:
    """Why code could not place a question, in words that say what to change."""
    said = ", ".join(f"“{w}”" for w in missed.words[:3])
    label = measures[missed.near[0]]["label"] if missed.near and missed.near[0] in measures else None
    if missed.reason == "several":
        return "That asks for more than one figure, place or period. Ask for one at a time."
    if missed.reason == "breakdown":
        return "A list or a comparison needs the language model, which is not answering here. Ask for one figure, or " \
               "open the finance screens for the breakdown."
    if missed.reason == "time":
        return f"{label or 'That figure'} is not kept for that period. Ask for it without one, or for another period."
    if missed.reason == "definition":
        return "That is not a figure in the catalogue, so it has no definition here."
    if missed.words and missed.near:
        return f"No figure was shown, because {said} could change which one you mean. Ask for it by name."
    return "That does not name a figure in the catalogue. Ask for one by its name."


def _options(actor: Actor, measures, ids, context: Mapping | None = None) -> list[str]:
    """Questions that do have an answer: the nearest first, then what the page is about."""
    return _asks(actor, measures, [*ids, *_here(actor, context), *USUAL], 3)


# -- a certified answer ----------------------------------------------------------------------------------
def _tile_period(measure: Mapping, period: str | None, as_of) -> str | None | Missed:
    """The period a tile draws this figure for, so that "year to date" and "now" are the same for a balance."""
    return fitting(measure, period, as_of) or figures.default_period(measure)


def _widget_for(actor: Actor, pub, found: Found, measure: Mapping) -> str | None:
    """A tile that draws this very figure: the library's where it has one, else one made once for this person."""
    from app.modules.boards import tiles

    period = _tile_period(measure, found.period, pub["as_of"])
    if found.slice == figures.GROUP:
        for id_, w in tiles.library().items():
            element = w["spec"].get("element") or {}
            if w["type"] == "kpi" and w["spec"]["kind"] == "tile" and element.get("measure") == found.kpi \
                    and not element.get("filters") and _tile_period(measure, element.get("period"), pub["as_of"]) == period:
                return id_
    at = {"k": found.kpi, "s": found.slice, "p": period or "", "by": actor.id}
    with db.engine().begin() as conn:
        conn.execute(text("SELECT pg_advisory_xact_lock(hashtext(:key))"), {"key": f"ask_tile:{json.dumps(at)}"})
        held = conn.execute(text("SELECT widget FROM di.ask_tiles WHERE kpi=:k AND slice=:s AND period=:p "
                                 "AND made_by=:by"), at).scalar()
        if held:
            return held
        element = {"measure": found.kpi, **({"period": found.period} if found.period else {})}
        title = measure["label"] if found.slice == figures.GROUP else f"{measure['label']}, {found.slice}"
        made = tiles.make(conn, actor, {
            "type": "kpi", "title": title[:120], "kpi": found.kpi, "domain": domain_of(found.kpi), "route": "certified",
            "request": {"kpi": found.kpi, "slice": found.slice}, "source": "ask",
            "spec": {"kind": "tile", "element": element}})
        conn.execute(text("INSERT INTO di.ask_tiles(kpi, slice, period, made_by, widget) VALUES(:k,:s,:p,:by,:w)"),
                     {**at, "w": made})
    return made


def _rests_on(actor: Actor, pub, kpi: str, slice_: str) -> dict[str, str]:
    """The domains a certified figure reads and the rows it is about, as `computed_reads` writes them."""
    domains = domains_of_measures([kpi])
    _, _, place = figures.locate(pub, slice_)
    rows = grants_setting(rows_open(actor, domains) if place is None else (place,))
    return {d: rows for d in domains}


def certified(actor: Actor, question: str, found: Found, *, tile: bool = True) -> dict:
    """{card, kpi, slice, reads, tracked}: the KPI itself, read by the figures service as the actor."""
    with acting_as(actor):
        pub = figures.active_load()
        measure = model_for(pub["semantic_version"]).measures[found.kpi]
        state, say = measure_states(pub)[found.kpi], names({found.kpi: measure})[found.kpi].spoken
        if found.kind == "definition":
            card = cards.definition_card(question, measure, state, say, pub)
            return {"card": card, "kpi": found.kpi, "slice": None, "reads": {}, "tracked": False}
        fig = figures.figure(actor, found.kpi, found.slice, period=found.period)
        _, _, place = figures.locate(pub, fig["slice"])
        tracked = not figures.within(rows_open(actor, domains_of_measures([found.kpi])), place)
        card = cards.figure_card(question, measure, state, fig, say, kind=found.kind, tracked=tracked)
        if tile and not tracked:
            found = Found(found.kpi, fig["slice"], found.period, found.kind)
            if widget := _widget_for(actor, pub, found, measure):
                card["widget"] = widget
        return {"card": card, "kpi": found.kpi, "slice": fig["slice"], "tracked": tracked,
                "reads": _rests_on(actor, pub, found.kpi, fig["slice"])}


def by_code(actor: Actor, question: str) -> dict | None:
    """The card code alone gives, for the evaluation (scripts/evaluate.py): nothing is stored. None: code cannot place it."""
    with acting_as(actor):
        pub = figures.active_load()
        found = match(question, model_for(pub["semantic_version"]).measures, _places(pub), pub["as_of"])
        if isinstance(found, Missed):
            return None
        return {**certified(actor, question, found, tile=False)["card"], "asked_period": found.period}


def place_filter(pub, slice_: str | None) -> dict:
    """A slice as a request's filter, by name: {"project": ["Treppan Tower"]}."""
    name, page, _ = figures.locate(pub, slice_)
    return {k: [name] for k in page}


# -- asking ------------------------------------------------------------------------------------------------
def _row(conn, sql: str, **params) -> dict | None:
    row = conn.execute(text(sql), params).mappings().first()
    return dict(row) if row else None


def _by_key(actor: Actor, key: str) -> dict | None:
    with db.engine().connect() as conn:
        return _row(conn, "SELECT * FROM di.ask_answers WHERE asker=:a AND key=:k", a=actor.id, k=key)


def _audit(conn, action: str, object_id: str, channel: str, **what) -> None:
    """Which figure was asked for and how it ended. Never the question: it may hold a figure or a name."""
    audit.record(conn, action, "answer", object_id, after={"channel": channel, **{k: v for k, v in what.items() if v}})


def _refuse(actor: Actor, channel: str, error: DataError, found: Found | Missed | None) -> DataError:
    with db.engine().begin() as conn:
        _audit(conn, "ask.refused", cards.new_id(), channel, code=error.code,
               reason=getattr(found, "reason", None), kpi=getattr(found, "kpi", None), slice=getattr(found, "slice", None))
    return error


def ask(actor: Actor, question: str, context: Mapping | None = None, *, key: str, channel: str = "app") -> dict:
    """Ask as this person. Answers the stored row: `answered` at once when code can place the question, `working` when
    the planner has it (see `wait`). A question that gets no answer raises `invalid` with `current.options`."""
    question = re.sub(r"\s+", " ", question or "").strip()
    if not question:
        raise DataError("invalid", "Ask a question.")
    if actor.previewing:
        raise DataError("forbidden", "Asking is off while you preview a role.")
    context = {k: v for k, v in (context or {}).items() if v}
    with acting_as(actor):
        if held := _by_key(actor, key):
            return _same(held, question, context)
        pub = figures.active_load()
        measures = model_for(pub["semantic_version"]).measures
        page = about(actor, context)
        if GREETING.fullmatch(question) or DESTRUCTIVE.search(question):
            raise _refuse(actor, channel, _refusal("Ask about a figure in the finance data.",
                                                   _options(actor, measures, [], context)), None)
        found = match(question, measures, _places(pub), pub["as_of"], page)
        if isinstance(found, Missed) and (limit := capability_boundary(question)):
            detail = limit["clarification"].removesuffix(" Here are questions I can answer.")
            raise _refuse(actor, channel, _refusal(detail, _options(actor, measures, [], context)), found)
        if egress.model_ready() and (isinstance(found, Missed) and found.reason != "time" or getattr(found, "kind", "") == "why"):
            return _queue(actor, pub, question, context, page, found, key, channel)
        if isinstance(found, Missed):
            raise _refuse(actor, channel, _refusal(_why_not(found, measures), _options(actor, measures, found.near, context)), found)
        try:
            made = certified(actor, question, found, tile=channel == "app")
        except DataError as error:
            error.current = {"options": _options(actor, measures, [], context)}
            raise _refuse(actor, channel, error, found) from error
        return _store(actor, pub, question, context, key, channel, made)


def _same(held: dict, question: str, context: Mapping) -> dict:
    if held["question"] != question or held["context"] != context:
        raise DataError("invalid", "This Idempotency-Key was used for a different question.")
    return held


def _store(actor: Actor, pub, question: str, context: Mapping, key: str, channel: str, made: dict | None,
           job: str | None = None) -> dict:
    id_ = cards.new_id()
    values = {"id": id_, "a": actor.id, "k": key, "ch": channel, "q": question, "c": json.dumps(dict(context)),
              "p": pub["id"], "j": job, "scope": results.stamp(actor)}
    made = made or {}
    card = dict(made.get("card") or {}, id=id_) if made else None
    with db.engine().begin() as conn:
        row = _row(conn, """
            INSERT INTO di.ask_answers(id, asker, key, channel, question, context, status, route, kpi, slice, card, tracked,
                                       job_id, publication_id, computed_scope, computed_reads, finished_at)
            VALUES(:id, :a, :k, :ch, :q, CAST(:c AS jsonb), :status, :route, :kpi, :slice, CAST(:card AS jsonb), :tracked,
                   :j, :p, :scope, CAST(:reads AS jsonb), CASE WHEN :status = 'working' THEN NULL ELSE now() END)
            ON CONFLICT (asker, key) DO NOTHING RETURNING *""", **values, status="answered" if made else "working",
                   route=card and card["route"], kpi=made.get("kpi"), slice=made.get("slice"),
                   card=json.dumps(db.json_safe(card)) if card else None, tracked=bool(made.get("tracked")),
                   reads=json.dumps(made["reads"]) if made else None)
        if row and made:
            _audit(conn, "ask.answered", id_, channel, route=card["route"], kpi=made.get("kpi"), slice=made.get("slice"),
                   kind=card["kind"])
    return row or _same(_by_key(actor, key), question, context)


# -- the planner's part ------------------------------------------------------------------------------------
def _page_filters(actor: Actor, pub, page: Found | None) -> dict:
    if page is None:
        return {}
    _, cut = figures.resolve_slice(actor, pub, page.slice)
    return {**cut, **({"period": page.period} if page.period else {})}


def _queue(actor: Actor, pub, question: str, context: Mapping, page: Found | None, found, key: str, channel: str) -> dict:
    """Hand the question to the planner, with what the page shows said in the question."""
    measures = model_for(pub["semantic_version"]).measures
    planned = question
    if page and page.kpi and not isinstance(found, Found):
        place = "" if page.slice == figures.GROUP else f" for {page.slice}"
        planned = f"{question} (asked on the figure {measures[page.kpi]['label']}{place})"
    payload = {"question": question, "planned": planned, "filters": _page_filters(actor, pub, page), "channel": channel,
               "found": [found.kpi, found.slice, found.period] if isinstance(found, Found) else None}
    try:
        job = submit(KIND, payload, f"ask:{key}", pinned_pub=pub)
    except ServiceError as error:
        raise DataError("invalid" if error.status_code < 500 else "data_unavailable", error.message) from error
    return _store(actor, pub, question, context, key, channel, None, job["job_id"])


def run(payload, pub, job, model, emit) -> dict:
    """The job: plan, compute, explain. What comes back as one certified KPI is read again by the figures service, so it
    is the same figure, with the same label, as everywhere else."""
    from app.platform.actor import current_actor

    actor, question = current_actor(), payload["question"]
    simple = Found(*payload["found"], kind="why") if payload.get("found") else None
    try:
        if not egress.model_ready():
            raise egress.NotForThisData()
        result = run_analysis(payload["planned"], "analytics", pub, payload["filters"], job["id"], model, emit)
    except ServiceError:
        if simple is None:
            raise
        return _finished(certified(actor, question, simple, tile=payload["channel"] == "app"))
    if result["status"] != "succeeded" or result.get("route") is None:
        if simple:
            return _finished(certified(actor, question, simple, tile=payload["channel"] == "app"))
        if result.get("type") == "glossary":
            return _finished(_glossary(question, result, pub))
        detail = result.get("clarification") or "Ask about a figure in the finance data."
        options = [o if isinstance(o, str) else o.get("label", "") for o in result.get("options") or []]
        return {"problem": {"code": "invalid", "detail": detail, "options": [o for o in options if o][:3]}}
    same = _plain_request(pub, result)
    if same:
        made = certified(actor, question, same, tile=payload["channel"] == "app")
        words = [w for w in [result["narrative"].get("headline"), *(result["narrative"].get("paragraphs") or [])] if w]
        made["card"].update(paragraphs=words, caveats=result["narrative"].get("caveats") or [])
        return _finished(made)
    return _finished({"card": cards.result_card(question, result, pub), "kpi": _one_kpi(result), "slice": None})


def _finished(made: dict) -> dict:
    """With what the whole job read, which a narrative may rest on, as well as the figure itself."""
    reads = {**made.pop("reads", {}), **json.loads(results.stamp_reads())}
    return {**made, "reads": reads}


def _glossary(question: str, result: Mapping, pub) -> dict:
    card = cards.result_card(question, {**result, "route": "composed", "route_label": "From the catalogue's definitions",
                                        "title": "What it means"}, pub)
    return {"card": card, "kpi": None, "slice": None}


def _one_kpi(result: Mapping) -> str | None:
    used = {m for r in result.get("requests") or [] for m in (r.get("measures") or [])}
    return used.pop() if len(used) == 1 else None


def _plain_request(pub, result: Mapping) -> Found | None:
    """The planner's request when it is one KPI for one place: the figures service then reads it instead."""
    requests = result.get("requests") or []
    if result.get("route") != "certified" or len(requests) != 1:
        return None
    request, filters = requests[0], dict(requests[0].get("filters") or {})
    place = next((k for k in ("project", "entity", "business") if k in filters), None)
    value = filters.pop(place) if place else None
    value = value if isinstance(value, list) else [value] if value else []
    used = result.get("provenance", {}).get("filters") or {}
    if filters or len(value) > 1 or any(request.get(k) for k in ("group_by", "date_from", "date_to")):
        return None
    slice_ = value[0] if value else used.get("project") or used.get("entity") or used.get("business") or figures.GROUP
    try:
        name, _, _ = figures.locate(pub, slice_)
    except DataError:
        return None
    return Found(request["measures"][0], name, request.get("period") or used.get("period"))


def persist(conn, job, result) -> dict:
    """In the transaction that marks the job done. The job itself keeps only the answer's id."""
    row = _row(conn, "SELECT * FROM di.ask_answers WHERE job_id=:j FOR UPDATE", j=job["id"])
    if row is None:
        return {"status": "succeeded"}
    if problem := result.get("problem"):
        conn.execute(text("UPDATE di.ask_answers SET status='refused', problem=CAST(:p AS jsonb), finished_at=now() "
                          "WHERE id=:id"), {"id": row["id"], "p": json.dumps(problem)})
        _audit(conn, "ask.refused", row["id"], row["channel"], code=problem["code"], reason="planner")
        return {"status": "succeeded", "answer": row["id"]}
    card = dict(result["card"], id=row["id"])
    conn.execute(text("""UPDATE di.ask_answers SET status='answered', route=:r, kpi=:k, slice=:s, tracked=:t,
        card=CAST(:c AS jsonb), computed_reads=CAST(:reads AS jsonb), finished_at=now() WHERE id=:id"""),
        {"id": row["id"], "r": card["route"], "k": result.get("kpi"), "s": result.get("slice"),
         "t": bool(result.get("tracked")), "c": json.dumps(db.json_safe(card)), "reads": json.dumps(result["reads"])})
    _audit(conn, "ask.answered", row["id"], row["channel"], route=card["route"], kpi=result.get("kpi"),
           slice=result.get("slice"), kind=card["kind"])
    return {"status": "succeeded", "answer": row["id"]}


register_job(KIND, run, persist=persist)


# -- reading an answer ----------------------------------------------------------------------------------------
def _covered(actor: Actor, row: Mapping) -> bool:
    if row["tracked"]:
        return figures.sees(actor, row["kpi"], row["slice"])
    return results.row_visible(row, actor)


def own(actor: Actor, answer_id: str) -> dict:
    """The asker's own row, whatever its state. Anybody else's is `not_found`."""
    with db.engine().connect() as conn:
        row = _row(conn, "SELECT * FROM di.ask_answers WHERE id=:id AND asker=:a", id=answer_id, a=actor.id)
    if row is None:
        raise DataError("not_found", "No such answer.")
    return row


def settled(actor: Actor, row: dict) -> dict | None:
    """The card, or None while the planner is working. A question that got no answer raises its problem."""
    if row["status"] == "working":
        with db.engine().connect() as conn:
            row = _row(conn, "SELECT * FROM di.ask_answers WHERE id=:id", id=row["id"])
            job = _row(conn, "SELECT status, error FROM ops.jobs WHERE id=:id", id=row["job_id"])
    if row["status"] == "working":
        if job and job["status"] != "failed":
            return None
        code = ((job or {}).get("error") or {}).get("code", "")
        down = code == "data_unavailable" or code.startswith(("model", "retry"))
        with acting_as(actor):
            options = _options(actor, model_for(figures.active_load()["semantic_version"]).measures, [])
        raise _refusal(MODEL_DOWN if down else COULD_NOT, options, "data_unavailable" if down else "invalid")
    if row["status"] == "refused":
        raise _refusal(row["problem"]["detail"], row["problem"].get("options") or [], row["problem"]["code"])
    if not _covered(actor, row):
        raise DataError("out_of_scope", results.NO_LONGER)
    return row["card"]


def answer(actor: Actor, answer_id: str) -> dict | None:
    """The asker's own card by id, while their access still covers it."""
    return settled(actor, own(actor, answer_id))


def wait(actor: Actor, row: dict, seconds: float) -> dict | None:
    """The card, waiting at most this long. None when the planner is still at work."""
    until = time.monotonic() + seconds
    while (card := settled(actor, row)) is None and time.monotonic() < until:
        time.sleep(0.3)
    return card


def partial(row: Mapping, after: int) -> tuple[int, list[dict]]:
    """What the planner has written since `after`: stages, and checked parts of the answer."""
    events = db.all_rows("""SELECT e.id, e.stage, e.detail, j.attempts FROM ops.job_events e JOIN ops.jobs j ON j.id=e.job_id
                            WHERE e.job_id=:j AND e.id>:after ORDER BY e.id""", {"j": row["job_id"], "after": after})
    out = []
    for e in events:
        after = e["id"]
        if e["stage"] != "answer_chunk":
            out.append({"type": "stage", "stage": e["stage"]})
        elif e["detail"].get("attempt") == e["attempts"]:
            said = e["detail"].get("narrative") or {}
            out.append({"type": "partial", "words": [w for w in [said.get("headline"), *(said.get("paragraphs") or [])] if w]})
    return after, out


def card_for_room(actor: Actor, answer_id: str) -> dict:
    """For Datarooms: the card to post and what it rests on. Only for an answer this person asked themselves."""
    card = answer(actor, answer_id)
    if card is None:
        raise DataError("invalid", "The answer is still being worked out.")
    row = own(actor, answer_id)
    out = {"card": {k: card[k] for k in ("route", "title", "value", "note", "widget") if card.get(k) is not None},
           "reads": row["computed_reads"]}
    return {**out, **({"kpi": row["kpi"]} if row["kpi"] else {}), **({"slice": row["slice"]} if row["slice"] else {})}


# -- questions to try, boards and tiles from a sentence -----------------------------------------------------------
def suggestions(actor: Actor, context: Mapping | None = None, limit: int = 6) -> list[str]:
    """Questions this person can ask here and get an answer to: what the page is about first."""
    with acting_as(actor):
        pub = figures.active_load()
        measures = model_for(pub["semantic_version"]).measures
        out = _asks(actor, measures, [*_here(actor, context), *USUAL], limit)
        if egress.model_ready() and opens_whole(actor, ["COLLECTIONS_VS_PLAN", "AR_OVERDUE"]):
            out = [*out[:limit - 1], "Which projects have the most overdue receivables?"]
        return out


def _here(actor: Actor, context: Mapping | None) -> list[str]:
    """The KPIs the page is about."""
    page = about(actor, context)
    return [*([page.kpi] if page and page.kpi else []), *(_board_kpis(actor, context["board"]) if (context or {}).get("board") else [])]


def _board_kpis(actor: Actor, board_id: str) -> list[str]:
    from app.modules.boards import service as boards
    from app.modules.boards import tiles

    try:
        pages = boards.board(actor, board_id)["pages"]
    except DataError:
        return []
    placed = [t["widget"] for p in pages for t in p["widgets"]]
    return [w["kpi"] for w in tiles.definitions(placed).values() if w["type"] == "kpi"]


def tiles_from_sentence(actor: Actor, sentence: str) -> dict:
    """The tiles a sentence names, by code alone: "cash balance, receivables outstanding and DSO for Treppan Tower".
    {tiles: [{widget, kpi, slice, title}], missed: [the parts that name no figure]}."""
    with acting_as(actor):
        pub = figures.active_load()
        measures, where = model_for(pub["semantic_version"]).measures, _places(pub)
        out, missed, closed = [], [], False
        whole = match(sentence, measures, where, pub["as_of"])
        parts = [sentence] if isinstance(whole, Found) else re.split(r"\s*(?:[,;]|\band\b|\bwith\b)\s*", sentence)
        for part_ in [p for p in parts if tokens(p)]:
            found = match(part_, measures, where, pub["as_of"])
            named = isinstance(found, Found) and found.kind != "definition"
            if not named or not figures.sees(actor, found.kpi, found.slice):
                missed.append(part_)
                closed = closed or named
                continue
            measure = measures[found.kpi]
            name, _, _ = figures.locate(pub, found.slice)
            widget = _widget_for(actor, pub, Found(found.kpi, name, found.period), measure)
            if widget not in [t["widget"] for t in out]:
                out.append({"widget": widget, "kpi": found.kpi, "slice": name,
                            "title": measure["label"] if name == figures.GROUP else f"{measure['label']}, {name}"})
        if not out and closed:
            raise _refusal("Those figures are outside your access.", _options(actor, measures, []), "out_of_scope")
        if not out:
            raise _refusal("No figure was recognised in that. Name one or more.",
                           _options(actor, measures, near(set(tokens(sentence)), names(measures))))
        return {"tiles": out, "missed": missed}


def board_from_sentence(actor: Actor, sentence: str, key: str) -> dict:
    """The designer's own request (app/modules/boards/design.py): {job, status}. It needs the model."""
    from app.modules.boards import design

    with acting_as(actor):
        return design.from_sentence(actor, sentence, key)


