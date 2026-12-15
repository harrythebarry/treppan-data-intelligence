"""A claim made from something said in a room or a meeting is as private as what was said: whoever started it reads it,
and whoever may read that message or statement now. For everybody else there is no such case, on any path. Each test has
somebody who may read the source and somebody who covers the same figure and may not."""

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.brain import BrainNotFound
from app.brain.schemas import MeetingStatements, Person, Positions, Statement
from app.db import engine
from app.modules.evidence import cases
from app.platform.actor import Position
from tests.evidence.conftest import NOW, RAISE
from tests.evidence.test_claims import HARD, Liar
from tests.evidence.test_packs import words
from tests.lens.conftest import COLLECTIONS, TOWER, outbox
from tests.test_lenses import drain

SAID = "Collections vs plan at Treppan Tower is at least 55%"
AT = {"kpi": COLLECTIONS, "slice": TOWER}
PATHS = [("/cases", {"queue": "all"}), ("/cases", {"queue": "review"}), ("/search", {"q": "Claim"}),
         ("/search", {"q": "statement"}), ("/search", {"q": "Collections"}), ("/evidence/figure", AT), ("/evidence/context", AT),
         ("/home/summary", None), ("/home/needs-you", None), ("/home/daily", None), ("/evidence/tracked", None), ("/tasks", None)]


def nothing_of(ev, who, case, *names):
    """Not one answer gives this person the case, the number claimed, who claimed it or where it was said."""
    missing = ev.ask(who, "GET", "/cases/case-that-never-was", expect=404).json()
    for method, path, body in (("GET", f"/cases/{case}", None), ("POST", f"/cases/{case}:rerun", None),
                               ("POST", f"/cases/{case}:decide", {"what": "accept"}), ("DELETE", f"/claims/{case}", None),
                               ("POST", f"/claims/{case}:restore", None)):
        answer = ev.ask(who, method, path, body, expect=404)
        if method == "GET":
            assert {k: v for k, v in answer.json().items() if k != "requestId"} == \
                {k: v for k, v in missing.items() if k != "requestId"}
        assert not [n for n in ("55", case, *names) if n in answer.text.replace(answer.json().get("requestId") or "-", "")]
    ev.ask(who, "POST", "/evidence-packs", {"type": "case", "id": case}, expect=404)
    for path, params in PATHS:
        answer = ev.ask(who, "GET", path, params=params)
        assert answer.status_code == 200, (path, answer.text)
        assert not [n for n in ("55.0", "55%", case, *names) if n in answer.text], (path, answer.text)


def around(ev, who):
    body = ev.ask(who, "GET", "/evidence/figure", params=AT, expect=200).json()
    return [a["id"] for a in body["around"]], body["hiddenCount"]


@pytest.fixture
def people(ev):
    """rania and yusuf both cover the figure at the group; omar too."""
    ev.brain.people_by_id["omar"] = (Person("omar", "Omar Haddad", "Finance manager", "OH"), Positions(
        "omar", True, (Position("fc", "group", None),), frozenset({"data.finance:read", "datarooms:open"})))
    return ev


NAMES = ("hana", "Hana", "Dataroom", "Quiet room")


@pytest.fixture
def room(people):
    """hana's room with rania in it. yusuf covers the figure and is not a member."""
    made = people.post("hana", "/rooms", {"title": "Quiet room on the tower", "subject": {"kind": "blank"}, **AT}, expect=201)
    people.post("hana", f"/rooms/{made['id']}/members", {"person": "rania"})
    return made["id"]


def claim_in(ev, room, held):
    """hana's claim from a message of hers: held, which only she reads, or with the figure as its evidence."""
    body = {"text": SAID} | ({} if held else {"evidence": [{"kind": "figure", "ref": COLLECTIONS}]})
    message = ev.post("hana", f"/rooms/{room}/messages", body, expect=201)
    seen = next(m for m in ev.get("rania", f"/rooms/{room}/messages") if m["id"] == message["id"])
    assert ("text" not in seen) is held, seen
    case = ev.post("hana", "/claims", {"kpi": COLLECTIONS, "where": "Dataroom", "source": {"room": room, "message": message["id"]}},
                   expect=201)["id"]
    return case, message["id"]


def opens(ev, who, case):
    answer = ev.ask(who, "GET", f"/cases/{case}", expect=200)
    assert "55.0%" in answer.text
    assert case in [c["id"] for c in ev.get(who, "/cases", queue="all")] and case in around(ev, who)[0]
    return answer.json()


@pytest.mark.parametrize("held", [True, False])
def test_a_claim_from_a_room_is_not_there_for_somebody_who_only_covers_its_figure(people, room, held):
    ev, before = people, around(people, "yusuf")
    case, _ = claim_in(ev, room, held)
    assert SAID in opens(ev, "hana", case)["subject"]
    nothing_of(ev, "yusuf", case, *NAMES)
    assert around(ev, "yusuf") == before                            # not even counted
    ev.post("hana", f"/cases/{case}:decide", {"what": "override", "reason": "Said before the correction to 55%"})
    nothing_of(ev, "yusuf", case, *NAMES)                           # nor once it is a record


def test_a_member_reads_the_claim_of_a_message_they_may_read_and_not_of_a_held_one(people, room):
    ev = people
    shown, _ = claim_in(ev, room, held=False)
    assert opens(ev, "rania", shown)["claimant"] == "hana"
    ev.ask("hana", "DELETE", f"/claims/{shown}", expect=200)        # so that nothing of it is left to find below
    held, _ = claim_in(ev, room, held=True)
    nothing_of(ev, "rania", held, "hana", "Hana", "Dataroom")
    opens(ev, "hana", held)


def test_a_member_who_is_removed_loses_the_claim_and_its_claimant_keeps_it(people, room):
    ev = people
    case, _ = claim_in(ev, room, held=False)
    opens(ev, "rania", case)
    ev.ask("hana", "DELETE", f"/rooms/{room}/members/rania", expect=200)
    nothing_of(ev, "rania", case, *NAMES)
    opens(ev, "hana", case)


def test_a_message_taken_back_takes_its_claim_from_everybody_but_its_claimant(people, room):
    ev = people
    case, message = claim_in(ev, room, held=False)
    opens(ev, "rania", case)
    ev.ask("hana", "DELETE", f"/rooms/{room}/messages/{message}", expect=200)
    nothing_of(ev, "rania", case)
    mine = opens(ev, "hana", case)
    assert SAID not in mine["subject"]                              # the words went with the message


@pytest.fixture
def meeting(people, monkeypatch):
    """A meeting that hana and rania may read."""
    ev, readers, inner = people, {"hana", "rania"}, people.brain.meeting_statements
    ev.brain.statements["mtg-1"] = MeetingStatements("mtg-1", "Closed-door review", NOW, None, (
        Statement(id="st-1", speaker_name="Layla Khoury", text=SAID),))

    def statements(acting, meeting_id):
        if acting not in readers:
            raise BrainNotFound(404, "not_found", "No such meeting.")
        return inner(acting, meeting_id)

    monkeypatch.setattr(ev.brain, "meeting_statements", statements)
    case = ev.post("hana", "/claims", {"kpi": COLLECTIONS, "where": "Closed-door review",
                                       "source": {"meeting": "mtg-1", "statement": "st-1"}}, expect=201)["id"]
    return case, readers


def test_a_claim_from_a_meeting_opens_for_whoever_may_read_the_meeting_now(people, meeting):
    ev, (case, readers) = people, meeting
    other = ev.ask("rania", "GET", f"/cases/{case}", expect=200)
    assert "55.0%" in other.text and SAID in other.json()["subject"]
    assert case in [c["id"] for c in ev.get("rania", "/cases", queue="all")]
    nothing_of(ev, "yusuf", case, "hana", "Closed-door", "Layla Khoury")
    readers.discard("rania")
    nothing_of(ev, "rania", case, "hana", "Closed-door", "Layla Khoury")
    readers.discard("hana")
    assert "Closed-door" in ev.ask("hana", "GET", f"/cases/{case}", expect=200).text     # it stays hers


def test_while_brain_is_away_only_its_claimant_reads_it(people, meeting):
    ev, (case, _) = people, meeting
    ev.brain.down = True
    try:
        ev.ask("hana", "GET", f"/cases/{case}", expect=200)
        ev.ask("rania", "GET", f"/cases/{case}", expect=404)
        assert ev.get("rania", "/cases", queue="all") == []
    finally:
        ev.brain.down = False


def test_a_statement_taken_out_of_the_minutes_takes_its_case_with_it(people, meeting):
    ev, (case, _) = people, meeting
    ev.brain.statements["mtg-1"] = MeetingStatements("mtg-1", "Closed-door review", NOW, None, ())
    ev.ask("rania", "GET", f"/cases/{case}", expect=404)
    assert SAID not in ev.ask("hana", "GET", f"/cases/{case}", expect=200).text


def test_a_pack_goes_with_the_private_claim_in_it(people, meeting):
    """rania's pack on the figure lists the claim while she may read the meeting. When she may not, that pack closes and a
    new one is made without it."""
    ev, (_, readers) = people, meeting
    made = {who: ev.post(who, "/evidence-packs", {"type": "figure", "kpi": COLLECTIONS, "slice": TOWER}, expect=202)["id"]
            for who in ("rania", "hana")}
    drain()
    assert SAID in words(ev, "hana", made["hana"])
    assert SAID in words(ev, "rania", made["rania"])
    readers.discard("rania")
    assert ev.ask("rania", "GET", f"/evidence-packs/{made['rania']}/download", expect=403).json()["code"] == "out_of_scope"
    again = ev.post("rania", "/evidence-packs", {"type": "figure", "kpi": COLLECTIONS, "slice": TOWER}, expect=202)["id"]
    drain()
    new = words(ev, "rania", again)
    assert "55" not in new and "statement" not in new and SAID in words(ev, "hana", made["hana"])


def test_a_page_of_cases_is_full_whatever_was_left_out(people, meeting, monkeypatch):
    """Two cases yusuf may read lie on both sides of claims he may not: his pages are whole and end where they should."""
    ev = people
    typed = [ev.post("rania", "/claims", {"text": "Collections vs plan is above 10%", "where": "Board", "kpi": COLLECTIONS},
                     expect=201)["id"] for _ in range(2)]
    for _ in range(3):
        ev.post("hana", "/claims", {"kpi": COLLECTIONS, "where": "Closed-door review",
                                    "source": {"meeting": "mtg-1", "statement": "st-1"}}, expect=201)
    typed.append(ev.post("rania", "/claims", {"text": "Collections vs plan is above 11%", "where": "Board", "kpi": COLLECTIONS},
                         expect=201)["id"])
    seen, cursor = [], None
    for _ in range(6):
        page = ev.ask("yusuf", "GET", "/cases", params={"queue": "all", "limit": 1, **({"cursor": cursor} if cursor else {})},
                      expect=200).json()
        seen += [c["id"] for c in page["items"]]
        assert len(page["items"]) == 1
        if not (cursor := page["next"]):
            break
    assert seen == typed[::-1]


def test_nobody_is_told_and_the_audit_keeps_neither_the_figure_nor_the_verdict(people, meeting):
    ev, (case, _) = people, meeting
    ev.ask("hana", "DELETE", f"/claims/{case}", expect=200)
    ev.ask("hana", "GET", f"/cases/{case}", expect=404)
    ev.post("hana", f"/claims/{case}:restore")
    ev.post("hana", f"/cases/{case}:decide", {"what": "accept"})
    ev.tick()
    assert not [n for n in outbox() if case in str(n)]
    kept = [str(e) for e in ev.get("rania", "/audit", object=case)]
    assert len(kept) == 4 and not [e for e in kept if "supported" in e or "contradicted" in e or COLLECTIONS in e or "mtg-1" in e]


def test_the_data_administrator_finds_nothing_of_a_withdrawn_private_claim_and_restores_a_typed_one(people, room):
    """nadia reads the whole audit and everybody's Recently deleted, and holds no figure."""
    ev = people
    private, message = claim_in(ev, room, held=True)
    typed = ev.post("hana", "/claims", {"text": SAID, "where": "Board", "kpi": COLLECTIONS}, expect=201)["id"]
    for case in (private, typed):
        ev.ask("hana", "DELETE", f"/claims/{case}", expect=200)

    def deleted(who):
        return ev.ask(who, "GET", "/deleted", params={"limit": 100}, expect=200)

    assert {private, typed} <= {d["id"] for d in deleted("hana").json()["items"]}
    assert typed in deleted("nadia").text and not [x for x in (private, message, room) if x in deleted("nadia").text]
    gone, never = (ev.ask("nadia", "POST", f"/deleted/claim/{x}:restore", expect=404).json() for x in (private, "case-that-never-was"))
    assert gone["code"] == never["code"] == "not_found" and gone["detail"] == never["detail"]
    ev.ask("hana", "GET", f"/cases/{private}", expect=404)          # it was not restored
    ev.ask("nadia", "POST", f"/deleted/claim/{typed}:restore", expect=200)
    opens(ev, "hana", typed)
    ev.ask("hana", "POST", f"/deleted/claim/{private}:restore", expect=200)
    opens(ev, "hana", private)
    ev.ask("hana", "DELETE", f"/claims/{private}", expect=200)
    ev.post("hana", f"/claims/{private}:restore")
    kept = ev.get("nadia", "/audit", object=private, limit=100)
    assert sorted(e["action"] for e in kept) == ["claim.checked", "claim.deleted", "claim.deleted", "claim.restored", "claim.restored"]
    assert not [e for e in kept if e.get("before") or e.get("after") or e.get("reason")]
    assert ev.get("nadia", "/audit", object=typed, q=COLLECTIONS)   # what the audit keeps of a claim that is nobody's secret


def test_a_private_claim_read_by_the_model_leaves_no_verdict_in_the_audit(people, meeting):
    ev = people
    ev.brain.statements["mtg-1"] = MeetingStatements("mtg-1", "Closed-door review", NOW, None, (
        Statement(id="st-1", speaker_name="Layla Khoury", text=HARD["text"]),))
    case = ev.post("hana", "/claims", {"kpi": COLLECTIONS, "where": "Closed-door review",
                                       "source": {"meeting": "mtg-1", "statement": "st-1"}}, expect=201)["id"]
    drain(Liar())
    assert ev.get("hana", f"/cases/{case}")["verdict"] == "supported"
    kept = ev.get("nadia", "/audit", object=case)
    assert [e["action"] for e in kept] == ["claim.checked", "claim.check_asked"]
    assert not [e for e in kept if e.get("before") or e.get("after") or e.get("reason")]


@pytest.mark.parametrize("empty", ["null", "{}", "[]", '""'])
def test_a_case_never_holds_an_empty_source(people, empty):
    """A JSON null is not an SQL null: kept, it would count as private in one place and as open in another."""
    with pytest.raises(IntegrityError), engine().begin() as conn:
        conn.execute(text("""INSERT INTO di.evidence_cases(kind,name,verdict,reviewer,created_by,source)
                             VALUES('claim','Claim check','cannot_check','hana','hana',CAST(:s AS jsonb))"""), {"s": empty})


def test_a_typed_claim_and_a_task_case_keep_their_rules(people):
    ev = people
    typed = ev.post("rania", "/claims", {"text": SAID, "where": "Board", "kpi": COLLECTIONS}, expect=201)["id"]
    assert "55.0%" in ev.ask("yusuf", "GET", f"/cases/{typed}", expect=200).text
    made = ev.raised(who="rania")
    ev.done(made["id"])
    assert ev.case_of("yusuf", made["id"])
    assert cases.readable.__doc__


def test_seeing_a_figure_through_one_task_opens_no_other_task_on_it(people):
    """daniel watches one of three tasks on the figure: the other two are not in his list, around the figure, or by id."""
    ev = people
    ev.brain.people_by_id["daniel"] = (Person("daniel", "Daniel Reyes", "Team member", "DR"), Positions(
        "daniel", True, (Position("emp", "project", "prj-trt"),), frozenset()))
    his = ev.raised(who="rania", title="Agree the handover plan", watchers=["daniel"])["id"]
    others = {ev.raised(who="rania", title=t)["id"]: t for t in ("Collect the overdue instalments", "Bring collections to plan")}
    for path, params in (("/evidence/tracked", None), ("/tasks", None), ("/evidence/figure", AT), ("/evidence/context", AT),
                         ("/tracked-tasks", None)):
        answer = ev.ask("daniel", "GET", path, params=params, expect=200).text
        assert not [x for pair in others.items() for x in pair if x in answer], path
        if "context" not in path:
            assert his in answer, path
    for id_ in others:
        for path in (f"/tasks/{id_}", f"/tasks/{id_}/evidence-description"):
            ev.ask("daniel", "GET", path, expect=404)
        ev.ask("rania", "GET", f"/tasks/{id_}", expect=200)
    ev.ask("daniel", "GET", f"/tasks/{his}", expect=200)
    assert set(others) <= {t["id"] for t in ev.get("rania", "/evidence/tracked")} and RAISE["kpi"] == COLLECTIONS
