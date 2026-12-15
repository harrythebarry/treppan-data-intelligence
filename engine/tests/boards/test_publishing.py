"""Publishing to a place, reading there as yourself, defaults, certification, history and filter sets."""

import pytest
from sqlalchemy import text

from app.db import engine

DELIVERY = {"scope": "department", "ref": "dep-dev-delivery"}


def outbox(type_=None):
    with engine().connect() as conn:
        return [dict(r) for r in conn.execute(text("SELECT * FROM di.outbox ORDER BY at, id")).mappings()
                if type_ in (None, r["type"])]


def published(who, place=DELIVERY, **kw):
    b = who.board("Delivery watch", **kw)
    return b, who.ok("POST", f"/boards/{b['id']}:publish", version=1, json=place)["board"]


def test_a_board_published_to_a_department_is_seen_only_there(person, audited):
    karim = person("karim")
    b, copy = published(karim, widgets=("w-ar-open", "w-free-cash"))
    assert (copy["scope"], copy["scopeRef"], copy["place"]) == ("department", "dep-dev-delivery",
                                                                "Development & Delivery")
    assert copy["publishedFrom"] == b["id"] and copy["behind"] is False and copy["locked"] is True
    seen = {p: copy["id"] in [x["id"] for x in person(p).all("/boards")]
            for p in ("layla", "yousef", "rania", "yusuf", "hana", "daniel")}
    assert seen == {"layla": True, "yousef": True, "rania": False, "yusuf": False, "hana": False, "daniel": False}
    person("yusuf").refused("GET", f"/boards/{copy['id']}", "not_found")
    theirs = person("layla").ok("GET", f"/boards/{copy['id']}")
    assert "publishedFrom" not in theirs and theirs["locked"] is True
    person("layla").refused("GET", f"/boards/{b['id']}", "not_found")          # the original stays the owner's
    person("layla").refused("PATCH", f"/boards/{copy['id']}", "not_owner", version=theirs["version"],
                            json={"title": "Mine"})
    karim.refused("PATCH", f"/boards/{copy['id']}", "invalid", version=copy["version"], json={"title": "Mine"})
    assert audited(copy["id"]) == ["board.published"]


def test_a_published_board_is_read_with_the_viewers_access(person):
    """Rania publishes group cash to the group. Hana opens the same board: cash is closed to her, and her receivables
    are her company's, not the group's."""
    rania, hana = person("rania"), person("hana")
    _, copy = published(rania, {"scope": "group"}, widgets=("w-free-cash", "w-ar-open"))
    board = hana.ok("GET", f"/boards/{copy['id']}")
    assert [t["widget"] for t in board["pages"][0]["widgets"]] == ["w-free-cash", "w-ar-open"]
    hana.refused("GET", "/widgets/w-free-cash/data", "out_of_scope")
    assert rania.ok("GET", "/widgets/w-free-cash/data")["figure"]["value"] is not None
    hers = hana.ok("GET", "/widgets/w-ar-open/data")["figure"]
    group = rania.ok("GET", "/widgets/w-ar-open/data")["figure"]
    assert hers["within"] == ["Development"] and hers["value"] < group["value"]
    person("yousef").refused("GET", "/widgets/w-ar-open/data", "out_of_scope")


def test_publishing_needs_the_right_at_that_level(person):
    karim, hana = person("karim"), person("hana")
    b = karim.board()
    path = f"/boards/{b['id']}:publish"
    for place in ({"scope": "group"}, {"scope": "company", "ref": "co-development"},
                  {"scope": "department", "ref": "dep-dev-sales"}):
        karim.refused("POST", path, "forbidden", version=1, json=place)
    karim.refused("POST", path, "invalid", version=1, json={"scope": "department"})
    karim.refused("POST", path, "version_conflict", version=9, json=DELIVERY)
    h = hana.board()
    hana.refused("POST", f"/boards/{h['id']}:publish", "forbidden", version=1,
                 json={"scope": "company", "ref": "co-development"})
    assert [p["name"] for p in karim.all("/boards/places")] == ["Development & Delivery"]
    assert hana.all("/boards/places") == []
    assert [p["scope"] for p in person("rania").all("/boards/places")] == ["group", "company", "department"]
    empty = karim.board("Empty", widgets=())
    karim.refused("POST", f"/boards/{empty['id']}:publish", "invalid", version=1, json=DELIVERY)


def test_a_board_published_to_a_company_is_seen_in_its_departments_and_projects(person):
    _, copy = published(person("rania"), {"scope": "company", "ref": "co-development"})
    for who, sees in (("hana", True), ("karim", True), ("layla", True), ("yusuf", False)):
        assert (copy["id"] in [x["id"] for x in person(who).all("/boards")]) is sees, who


def test_before_publishing_it_says_how_many_will_see_no_finance_figures(person):
    for who in ("yousef", "layla", "karim", "hana"):
        person(who).ok("GET", "/boards")           # they have opened the app
    rania, company = person("rania"), {"scope": "company", "ref": "co-development"}
    b = rania.board(widgets=("w-ar-open",))
    said = rania.ok("GET", f"/boards/{b['id']}/audience", params=company)
    assert said["name"] == "Fakhruddin Properties Development" and said["basis"]
    # Yousef, Layla and Karim see none. Hana does, and so does Rania, who is on one of its projects.
    assert (said["members"], said["noFinance"]) == (5, 3)
    answer = rania.ok("POST", f"/boards/{b['id']}:publish", version=1, json=company)
    assert answer["audience"]["noFinance"] == said["noFinance"]
    karim = person("karim")
    mine = karim.board()
    karim.refused("GET", f"/boards/{mine['id']}/audience", "forbidden", params={"scope": "group"})


def test_updating_a_copy_keeps_its_link_its_tiles_ids_and_tells_followers(person, audited):
    karim, layla = person("karim"), person("layla")
    b, copy = published(karim)
    layla.ok("POST", f"/boards/{copy['id']}:follow")
    b = karim.ok("PATCH", f"/boards/{b['id']}", version=1, json={"title": "Delivery this week"})
    mine = next(x for x in karim.ok("GET", f"/boards/{b['id']}/copies")["items"])
    assert mine["behind"] is True and mine["title"] == "Delivery watch"          # unchanged until it is updated
    b = karim.ok("POST", f"/boards/{b['id']}/pages/{b['pages'][0]['id']}/widgets", json={"widget": "w-ap-open"})
    fresh = karim.ok("POST", f"/boards/{b['id']}:publish", version=3, json=DELIVERY)["board"]
    assert fresh["id"] == copy["id"] and fresh["title"] == "Delivery this week" and fresh["behind"] is False
    was, now = copy["pages"][0], fresh["pages"][0]
    assert was["id"] == now["id"] and [t["id"] for t in was["widgets"]] == [t["id"] for t in now["widgets"]][:2]
    assert fresh["followers"] == 1
    told = outbox("board.updated")
    assert [(e["recipients"], e["text"]) for e in told] == [(["layla"], "“Delivery this week” was updated.")]
    assert audited(copy["id"])[-1] == "board.copy_updated"


def test_unpublishing_closes_it_and_publishing_again_brings_back_the_same_link(person, audited):
    karim, layla = person("karim"), person("layla")
    b, copy = published(karim)
    layla.ok("POST", f"/boards/{copy['id']}:follow")
    karim.refused("DELETE", f"/boards/{b['id']}", "invalid", version=1)          # it has a published copy
    layla.refused("POST", f"/boards/{copy['id']}:unpublish", "forbidden", version=copy["version"])
    karim.refused("POST", f"/boards/{copy['id']}:unpublish", "version_conflict", version=99)
    karim.ok("POST", f"/boards/{copy['id']}:unpublish", version=copy["version"])
    layla.refused("GET", f"/boards/{copy['id']}", "not_found")
    assert outbox("board.unpublished")[0]["recipients"] == ["layla"]
    again = karim.ok("POST", f"/boards/{b['id']}:publish", version=1, json=DELIVERY)["board"]
    assert again["id"] == copy["id"] and layla.ok("GET", f"/boards/{copy['id']}")["following"] is True
    karim.ok("POST", f"/boards/{copy['id']}:unpublish", version=again["version"])
    assert karim.ok("DELETE", f"/boards/{b['id']}", version=1)["type"] == "board"
    assert "board.unpublished" in audited(copy["id"])


def test_a_place_has_one_default_board(person):
    karim = person("karim")
    _, one = published(karim)
    _, two = published(karim)
    assert karim.ok("POST", f"/boards/{one['id']}:default", version=one["version"], json={"on": True})["isDefault"]
    karim.ok("POST", f"/boards/{two['id']}:default", version=two["version"], json={"on": True})
    mine = {b["id"]: b["isDefault"] for b in person("layla").all("/boards") if b["scope"] == "department"}
    assert mine == {one["id"]: False, two["id"]: True}
    person("layla").refused("POST", f"/boards/{one['id']}:default", "forbidden", version=1, json={"on": True})


def test_a_transferred_board_takes_its_copies_with_it(person):
    rania = person("rania")
    b, copy = published(rania, {"scope": "group"})
    rania.ok("POST", f"/boards/{b['id']}:transfer", version=1, json={"to": "yusuf"})
    mine = person("yusuf").ok("GET", f"/boards/{b['id']}/copies")["items"]
    assert [(c["id"], c["owner"], c["behind"]) for c in mine] == [(copy["id"], "yusuf", False)]


# -- certified boards ------------------------------------------------------------------------------------
@pytest.fixture
def signed(monkeypatch):
    """Finance has signed off two KPIs (none is, in the sample registry)."""
    from app.modules.boards import tiles

    real, state = tiles.measure_states, {"AR_OPEN", "FREE_CASH"}
    monkeypatch.setattr(tiles, "measure_states", lambda pub: {
        k: dict(v, state="certified" if k in state else v["state"]) for k, v in real(pub).items()})
    return state


def test_a_board_is_certified_only_when_every_tile_is(person, signed):
    rania, yusuf = person("rania"), person("yusuf")
    b = rania.board(widgets=("w-ar-open", "w-ap-open"))
    said = rania.refused("POST", f"/boards/{b['id']}:certify", "invalid", version=1)
    assert "These are not" in said["detail"]
    good = rania.board()
    c = rania.ok("POST", f"/boards/{good['id']}:certify", version=1)
    assert c["certified"] is True and c["certifiedBy"] == "rania"
    mine = yusuf.board()
    yusuf.refused("POST", f"/boards/{mine['id']}:certify", "forbidden", version=1)


def test_nothing_is_certified_on_the_sample_registry(person):
    rania = person("rania")
    b = rania.board()
    rania.refused("POST", f"/boards/{b['id']}:certify", "invalid", version=1)
    assert not any(x["certified"] for x in rania.all("/boards"))


def test_certification_ends_when_another_tile_is_placed(person, signed, audited):
    rania = person("rania")
    b = rania.board()
    path = f"/boards/{b['id']}"
    b = rania.ok("POST", path + ":certify", version=1)
    b = rania.ok("PATCH", path, version=2, json={"title": "Signed cash"})
    assert b["certified"] is True                       # a new name changes no tile
    b = rania.ok("POST", f"{path}/pages/{b['pages'][0]['id']}/widgets", json={"widget": "w-ap-open"})
    assert b["certified"] is False and "certifiedBy" not in b
    assert "board.uncertified" in audited(b["id"])


def test_certification_ends_when_a_kpi_loses_its_own(person, signed, audited):
    from app.modules.boards import service

    rania = person("rania")
    b = rania.board()
    rania.ok("POST", f"/boards/{b['id']}:certify", version=1)
    signed.discard("FREE_CASH")
    assert rania.ok("GET", f"/boards/{b['id']}")["certified"] is False        # at once, for every reader
    with engine().connect():
        assert service.sweep_certification() == 1
    assert service.sweep_certification() == 0 and audited(b["id"])[-1] == "board.uncertified"


def test_a_certified_board_is_deleted_only_by_who_certified_it(person, signed):
    rania, yusuf = person("rania"), person("yusuf")
    b = rania.board()
    path = f"/boards/{b['id']}"
    rania.ok("POST", path + ":certify", version=1)
    rania.ok("POST", path + ":transfer", version=2, json={"to": "yusuf"})
    said = yusuf.refused("DELETE", path, "not_owner", version=3)
    assert "only its certifying owner" in said["detail"]
    yusuf.refused("POST", path + ":uncertify", "forbidden", version=3, json={})     # nor lift it first
    mine = rania.board()
    rania.ok("POST", f"/boards/{mine['id']}:certify", version=1)
    assert rania.ok("DELETE", f"/boards/{mine['id']}", version=2)["type"] == "board"


# -- history -------------------------------------------------------------------------------------------------
def test_an_earlier_layout_comes_back_and_that_can_be_undone(person, audited):
    rania = person("rania")
    b = rania.board()
    path, page = f"/boards/{b['id']}", b["pages"][0]["id"]
    first = b["pages"][0]["widgets"]
    b = rania.ok("DELETE", f"{path}/pages/{page}/widgets/{first[0]['id']}", version=1)
    b = rania.ok("POST", f"{path}/pages/{page}/widgets", json={"widget": "w-ap-open"})
    b = rania.ok("POST", path + "/pages", version=3, json={"name": "More"})
    history = rania.ok("GET", path + "/versions")["items"]
    assert [(v["version"], v["action"]) for v in history] == [
        (4, "page.created"), (3, "widget.added"), (2, "widget_ref.deleted"), (1, "board.created")]
    assert history[0]["by"] == "rania" and len(history[-1]["pages"][0]["tiles"]) == 2
    b = rania.ok("POST", path + ":restore-version", version=4, json={"version": 1})
    assert [t["id"] for t in b["pages"][0]["widgets"]] == [t["id"] for t in first] and len(b["pages"]) == 1
    assert {x["type"] for x in rania.all("/boards/deleted")} == {"page", "widget_ref"}
    b = rania.ok("POST", path + ":restore-version", version=5, json={"version": 4})
    assert [p["name"] for p in b["pages"]] == ["Overview", "More"]
    assert [t["widget"] for t in b["pages"][0]["widgets"]] == ["w-ar-open", "w-ap-open"]
    rania.refused("POST", path + ":restore-version", "not_found", version=6, json={"version": 77})
    assert "board.layout_restored" in audited(b["id"])


def test_only_the_owner_reads_the_history(person):
    _, copy = published(person("karim"))
    person("layla").refused("GET", f"/boards/{copy['id']}/versions", "not_owner")


# -- filter sets ------------------------------------------------------------------------------------------------
def test_filter_sets_are_each_persons_own(person, audited):
    karim, layla = person("karim"), person("layla")
    _, copy = published(karim)
    path = f"/boards/{copy['id']}/filter-sets"
    s = layla.ok("POST", path, json={"name": "My tower", "filters": {"project": "Treppan Tower", "period": None}})
    assert s["filters"] == {"project": "Treppan Tower"}
    assert [x["name"] for x in layla.ok("GET", path)["items"]] == ["My tower"]
    assert karim.ok("GET", path)["items"] == []
    karim.refused("PATCH", f"{path}/{s['id']}", "not_found", version=1, json={"name": "Mine"})
    layla.refused("POST", path, "figure_in_title", json={"name": "Over 90", "filters": {"project": "x"}})
    layla.refused("POST", path, "invalid", json={"name": "Nothing", "filters": {}})
    s = layla.ok("PATCH", f"{path}/{s['id']}", version=1, json={"name": "The tower"})
    layla.refused("PATCH", f"{path}/{s['id']}", "version_conflict", version=1, json={"name": "x"})
    layla.ok("DELETE", f"{path}/{s['id']}", version=2)
    assert layla.ok("GET", path)["items"] == []
    assert layla.ok("POST", f"{path}/{s['id']}:restore")["name"] == "The tower"
    assert audited(s["id"]) == ["filter_set.created", "filter_set.updated", "filter_set.deleted",
                                "filter_set.restored"]


# -- templates ----------------------------------------------------------------------------------------------------
def test_a_template_made_from_a_board_is_the_persons_own_until_they_share_it(person):
    rania, hana = person("rania"), person("hana")
    b = rania.board()
    t = rania.ok("POST", f"/boards/{b['id']}:template", json={"title": "Morning cash", "question": "Where is cash?"})
    assert t["widgets"] == ["w-free-cash", "w-ar-open"]
    assert rania.ok("POST", "/boards:from-template", json={"template": t["id"]})["title"] == "Morning cash"
    assert t["id"] not in [x["id"] for x in hana.all("/templates")]
    shared = rania.ok("POST", f"/boards/{b['id']}:template", json={"title": "For all", "shared": True})
    assert shared["id"] in [x["id"] for x in hana.all("/templates")]
    hana.refused("DELETE", f"/templates/{shared['id']}", "not_owner", version=1)
    mine = hana.board()
    hana.refused("POST", f"/boards/{mine['id']}:template", "forbidden", json={"title": "For all", "shared": True})
    rania.ok("DELETE", f"/templates/{t['id']}", version=1)
    assert rania.ok("POST", f"/templates/{t['id']}:restore")["title"] == "Morning cash"


# -- work tiles -----------------------------------------------------------------------------------------------------
def test_a_work_tile_is_live_and_read_as_the_viewer(person, stub_brain):
    from datetime import date

    from app.brain import TaskRequest

    for n, owner in enumerate(("yousef", "yousef", "layla")):
        stub_brain.create_task("layla", TaskRequest(link_id=f"l{n}", project_id="prj-trt", owner_id=owner,
                                                    due_date=date(2027, 1, 15), title="Call the buyer"), f"k{n}")
    karim, layla = person("karim"), person("layla")
    offered = [t["id"] for t in karim.ok("GET", "/work-tiles")["items"]]
    assert "wk-department-dep-dev-delivery" in offered and "wk-project-prj-trt" in offered
    b = karim.board(widgets=("w-ar-open",))
    b = karim.ok("POST", f"/boards/{b['id']}/pages/{b['pages'][0]['id']}/widgets",
                 json={"widget": "wk-department-dep-dev-delivery"})
    copy = karim.ok("POST", f"/boards/{b['id']}:publish", version=2, json=DELIVERY)["board"]
    assert copy["pages"][0]["widgets"][1]["widget"] == "wk-department-dep-dev-delivery"
    data = layla.ok("GET", "/work-tiles/wk-project-prj-trt/data")
    assert {r["label"]: r["value"] for r in data["rows"]}["Yousef Saleh"] == 2
    assert stub_brain.calls_to("project_members")[-1]["acting"] == "layla"
    whole = layla.ok("GET", "/work-tiles/wk-department-dep-dev-delivery/data")
    assert [(r["label"], r["value"]) for r in whole["rows"]] == [("Tréppan Tower", 3)]
    stub_brain.down = True
    layla.refused("GET", "/work-tiles/wk-project-prj-trt/data", "data_unavailable")


def test_a_work_tile_stays_closed_to_somebody_brain_refuses(person, stub_brain):
    from app.brain import BrainForbidden

    def refuse(acting, project_id):
        stub_brain.calls.append(("project_members", {"acting": acting}))
        raise BrainForbidden(403, "forbidden", "Not yours.")

    stub_brain.project_members = refuse
    who = "karim"
    assert person(who).ok("GET", "/work-tiles")["items"]
    person(who).refused("GET", "/work-tiles/wk-project-prj-trt/data", "out_of_scope")
    assert stub_brain.calls_to("project_members")[-1]["acting"] == who
    person(who).refused("GET", "/work-tiles/wk-project-none/data", "not_found")


def test_departments_that_share_a_name_say_whose_they_are(monkeypatch):
    from types import SimpleNamespace as At

    from app.modules.boards import places

    org = At(companies=(At(id="c1", name="Trading"), At(id="c2", name="Hospitality")), projects=(),
             departments=(At(id="d1", name="Operations", company_id="c1"), At(id="d2", name="Operations", company_id="c2"),
                          At(id="d3", name="Sales", company_id="c2")))
    monkeypatch.setattr(places, "org", lambda: org)
    assert [places.name_of("department", d) for d in ("d1", "d2", "d3", "gone")] == [
        "Operations, Trading", "Operations, Hospitality", "Sales", "gone"]
