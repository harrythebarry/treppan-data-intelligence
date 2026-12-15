"""Boards, pages and tiles: the rules of web/src/features/data/mock/boards.ts, on the engine."""

import pytest


def ids(board, page=0):
    return [t["id"] for t in board["pages"][page]["widgets"]]


def widgets(board, page=0):
    return [t["widget"] for t in board["pages"][page]["widgets"]]


def test_a_new_board_is_the_persons_own_with_one_page_and_holds_no_figure(person, audited):
    rania = person("rania")
    b = rania.board("  Cash watch ")
    assert (b["title"], b["owner"], b["scope"], b["certified"], b["version"]) == ("Cash watch", "rania", "mine",
                                                                                False, 1)
    assert [p["name"] for p in b["pages"]] == ["Overview"] and b["defaultPage"] == 0
    assert [(t["widget"], t["size"], t["position"]) for t in b["pages"][0]["widgets"]] == [
        ("w-free-cash", "kpi", 0), ("w-ar-open", "kpi", 1)]
    assert b["following"] is False and b["locked"] is False
    assert audited(b["id"]) == ["board.created"]
    assert b["id"] in [x["id"] for x in rania.all("/boards")]
    assert rania.ok("GET", f"/boards/{b['id']}")["id"] == b["id"]


def test_somebody_elses_board_is_not_listed_opened_or_changed(person):
    b = person("rania").board()
    yusuf = person("yusuf")
    assert b["id"] not in [x["id"] for x in yusuf.all("/boards")]
    yusuf.refused("GET", f"/boards/{b['id']}", "not_found")
    yusuf.refused("PATCH", f"/boards/{b['id']}", "not_found", version=1, json={"title": "Mine"})
    yusuf.refused("POST", f"/boards/{b['id']}:duplicate", "not_found")
    yusuf.refused("POST", f"/boards/{b['id']}:follow", "not_found")


def test_a_title_a_page_name_and_a_description_carry_no_figure(person):
    rania = person("rania")
    rania.refused("POST", "/boards", "invalid", json={"title": " "})
    rania.refused("POST", "/boards", "figure_in_title", json={"title": "Below 90%"})
    rania.refused("POST", "/boards", "figure_in_title", json={"title": "Cash", "description": "Under 5 million"})
    rania.refused("POST", "/boards", "not_found", json={"title": "Cash", "widgets": ["w-none"]})
    b = rania.board()
    path = f"/boards/{b['id']}"
    rania.refused("PATCH", path, "figure_in_title", version=1, json={"title": "Over 5"})
    rania.refused("POST", path + "/pages", "figure_in_title", version=1, json={"name": "Top 5"})
    assert rania.ok("GET", path)["version"] == 1          # a refusal leaves nothing behind


def test_rename_describe_and_default_page(person, audited):
    rania = person("rania")
    b = rania.board()
    path = f"/boards/{b['id']}"
    b = rania.ok("PATCH", path, version=1, json={"title": "Treasury", "description": "Cash, week by week"})
    assert (b["title"], b["description"], b["version"]) == ("Treasury", "Cash, week by week", 2)
    b = rania.ok("PATCH", path, version=2, json={"description": "  "})
    assert "description" not in b
    rania.refused("PATCH", path, "invalid", version=3, json={"defaultPage": 4})
    assert audited(b["id"]) == ["board.created", "board.renamed", "board.updated"]


def test_a_stale_version_answers_with_the_board_as_it_is(person):
    rania = person("rania")
    b = rania.board()
    path = f"/boards/{b['id']}"
    rania.ok("PATCH", path, version=1, json={"title": "Treasury"})
    answer = rania.call("PATCH", path, version=1, json={"title": "Mine"})
    assert answer.status_code == 409
    assert answer.json()["code"] == "version_conflict" and answer.json()["current"]["title"] == "Treasury"
    for method, sub, body in [("DELETE", "", None), ("POST", "/pages", {"name": "More"}),
                              ("DELETE", f"/pages/{b['pages'][0]['id']}", None),
                              ("PATCH", f"/pages/{b['pages'][0]['id']}", {"name": "One"}),
                              ("PATCH", f"/pages/{b['pages'][0]['id']}/widgets/{ids(b)[0]}", {"move": 1}),
                              ("DELETE", f"/pages/{b['pages'][0]['id']}/widgets/{ids(b)[0]}", None)]:
        got = rania.refused(method, path + sub, "version_conflict", version=1, **({"json": body} if body else {}))
        assert got["current"]["version"] == 2
    assert rania.call("PATCH", path, json={"title": "x"}).status_code == 428


def test_the_same_key_makes_one_board(person):
    rania = person("rania")
    body = {"title": "Once", "widgets": []}
    first = rania.call("POST", "/boards", key="same-key", json=body)
    again = rania.call("POST", "/boards", key="same-key", json=body)
    assert first.status_code == 201 and again.json()["id"] == first.json()["id"]
    assert [x["title"] for x in rania.all("/boards")].count("Once") == 1


def test_delete_then_undo_brings_the_board_back(person, audited):
    rania = person("rania")
    b = rania.board()
    gone = rania.ok("DELETE", f"/boards/{b['id']}", version=1)
    assert gone["type"] == "board" and gone["id"] == b["id"] and gone["restoreUntil"]
    rania.refused("GET", f"/boards/{b['id']}", "not_found")
    assert [(x["type"], x["id"], x["name"]) for x in rania.all("/boards/deleted")] == [
        ("board", b["id"], "Cash watch")]
    person("yusuf").refused("POST", f"/boards/{b['id']}:restore", "not_found")
    back = rania.ok("POST", f"/boards/{b['id']}:restore")
    assert widgets(back) == widgets(b) and rania.all("/boards/deleted") == []
    rania.refused("POST", f"/boards/{b['id']}:restore", "not_found")
    assert audited(b["id"]) == ["board.created", "board.deleted", "board.restored"]


def test_from_a_template_the_tiles_are_the_templates(person):
    rania = person("rania")
    templates = rania.all("/templates")
    assert len(templates) > 20
    assert not any(c.isdigit() for t in templates for c in t["title"] + t["question"])
    t = next(t for t in templates if len(t["widgets"]) > 3)
    b = rania.ok("POST", "/boards:from-template", json={"template": t["id"]})
    assert b["title"] == t["title"] and widgets(b) == t["widgets"]
    named = rania.ok("POST", "/boards:from-template", json={"template": t["id"], "title": "Our view"})
    assert named["title"] == "Our view"
    rania.refused("POST", "/boards:from-template", "not_found", json={"template": "none"})


def test_a_duplicate_is_the_persons_own_with_new_ids(person):
    rania = person("rania")
    b = rania.board()
    b = rania.ok("POST", f"/boards/{b['id']}/pages", version=1, json={"name": "More"})
    b = rania.ok("PATCH", f"/boards/{b['id']}", version=2, json={"defaultPage": 1})
    d = rania.ok("POST", f"/boards/{b['id']}:duplicate")
    assert d["title"] == "Copy of Cash watch" and d["defaultPage"] == 1 and d["version"] == 1
    assert widgets(d) == widgets(b) and not set(ids(d)) & set(ids(b))


def test_transfer_by_the_owner_and_by_an_administrator(person, audited):
    rania, yusuf, nadia = person("rania"), person("yusuf"), person("nadia")
    b = yusuf.board("Board pack")
    path = f"/boards/{b['id']}:transfer"
    person("hana").refused("POST", path, "not_found", version=1, json={"to": "hana"})
    yusuf.refused("POST", path, "invalid", version=1, json={"to": "yusuf"})
    yusuf.refused("POST", path, "invalid", version=1, json={"to": "nobody"})
    rania.refused("POST", path, "forbidden", version=1, json={"to": "rania"})      # an administrator, to herself
    assert [x["title"] for x in nadia.all("/boards/others")] == ["Board pack"]
    moved = nadia.ok("POST", path, version=1, json={"to": "hana"})
    assert moved["owner"] == "hana" and moved["version"] == 2
    yusuf.refused("GET", f"/boards/{b['id']}", "not_found")
    assert person("hana").ok("GET", f"/boards/{b['id']}")["locked"] is False
    assert audited(b["id"])[-1] == "board.transferred"
    yusuf.refused("GET", "/boards/others", "forbidden")


def test_an_administrator_hands_a_board_over_but_does_not_edit_it(person):
    b = person("yusuf").board()
    for method, sub, body in [("PATCH", "", {"title": "Mine"}), ("DELETE", "", None),
                              ("POST", "/pages", {"name": "Mine"})]:
        answer = person("rania").call(method, f"/boards/{b['id']}{sub}", version=1,
                                      **({"json": body} if body else {}))
        assert answer.status_code in (403, 404)
    assert person("yusuf").ok("GET", f"/boards/{b['id']}")["version"] == 1


def test_following_is_each_persons_own_and_said_once(person, audited):
    rania = person("rania")
    b = rania.board()
    assert rania.ok("POST", f"/boards/{b['id']}:follow")["following"] is True
    again = rania.ok("POST", f"/boards/{b['id']}:follow")
    assert again["followers"] == 1 and again["version"] == 1      # following does not change the board
    off = rania.ok("POST", f"/boards/{b['id']}:unfollow")
    assert (off["following"], off["followers"]) == (False, 0)
    assert audited(b["id"]) == ["board.created", "board.followed", "board.unfollowed"]


def test_the_figures_of_a_followed_board_reach_home(person):
    rania = person("rania")
    b = rania.board()
    rania.ok("POST", f"/boards/{b['id']}:follow")
    followed = rania.ok("GET", "/home/followed")
    assert "w-free-cash" in str(followed)
    card = rania.ok("GET", "/home/summary")["modules"]["boards"]
    assert card["count"] == 1 and "Cash watch" in card["headline"]


def test_the_followers_of_a_kpi_are_those_whose_followed_board_draws_it(person):
    from app.modules.boards.service import followers_of_kpis

    rania, omar = person("rania"), person("omar")
    b = rania.board()
    rania.ok("POST", f"/boards/{b['id']}:follow")
    omar.ok("POST", "/boards/view-receivables:follow")
    assert followers_of_kpis(["FREE_CASH"]) == ["rania"]
    assert "omar" in followers_of_kpis(["AR_OVERDUE"])
    assert followers_of_kpis(["NET_VAT"]) == []
    rania.ok("DELETE", f"/boards/{b['id']}", version=b["version"])
    assert followers_of_kpis(["FREE_CASH"]) == []


# -- pages --------------------------------------------------------------------------------------------
def test_pages_are_added_named_filtered_and_moved_and_the_default_follows_its_page(person, audited):
    rania = person("rania")
    b = rania.board()
    path = f"/boards/{b['id']}"
    b = rania.ok("POST", path + "/pages", version=1, json={"name": " "})
    assert [p["name"] for p in b["pages"]] == ["Overview", "Page 2"]
    second = b["pages"][1]["id"]
    b = rania.ok("PATCH", f"{path}/pages/{second}", version=2, json={
        "name": "By project", "filters": {"company": "Development", "period": ""}})
    assert b["pages"][1]["filters"] == {"company": "Development"}
    b = rania.ok("PATCH", path, version=3, json={"defaultPage": 1})
    b = rania.ok("POST", f"{path}/pages/{second}:move", version=4, json={"delta": -1})
    assert [p["name"] for p in b["pages"]] == ["By project", "Overview"] and b["defaultPage"] == 0
    rania.refused("POST", f"{path}/pages/{second}:move", "invalid", version=5, json={"delta": -1})
    t = rania.all("/templates")[0]
    b = rania.ok("POST", path + "/pages", version=5, json={"name": "", "template": t["id"]})
    assert b["pages"][2]["name"] == t["title"] and widgets(b, 2) == t["widgets"]
    assert audited(second) == ["page.created", "page.updated", "page.moved"]


def test_the_last_page_stays_and_a_deleted_page_returns_to_its_place_and_its_role(person, audited):
    rania = person("rania")
    b = rania.board()
    path = f"/boards/{b['id']}"
    first = b["pages"][0]["id"]
    rania.refused("DELETE", f"{path}/pages/{first}", "last_page", version=1)
    b = rania.ok("POST", path + "/pages", version=1, json={"name": "Middle"})
    b = rania.ok("POST", path + "/pages", version=2, json={"name": "End"})
    middle = b["pages"][1]["id"]
    b = rania.ok("PATCH", path, version=3, json={"defaultPage": 1})
    assert rania.ok("DELETE", f"{path}/pages/{middle}", version=4)["type"] == "page"
    b = rania.ok("GET", path)
    assert [p["name"] for p in b["pages"]] == ["Overview", "End"] and b["defaultPage"] == 0 and b["version"] == 5
    assert rania.all("/boards/deleted")[0]["parent"] == b["id"]
    b = rania.ok("POST", f"{path}/pages/{middle}:restore")
    assert [p["name"] for p in b["pages"]] == ["Overview", "Middle", "End"] and b["defaultPage"] == 1
    rania.refused("POST", f"{path}/pages/{middle}:restore", "not_found")
    other = rania.board("Other")
    rania.refused("POST", f"/boards/{other['id']}/pages/{middle}:restore", "not_found")
    assert audited(middle) == ["page.created", "page.deleted", "page.restored"]


# -- tiles --------------------------------------------------------------------------------------------
def test_tiles_are_placed_moved_resized_removed_and_put_back(person, audited):
    rania = person("rania")
    b = rania.board()
    path, page = f"/boards/{b['id']}", b["pages"][0]["id"]
    bar = next(w["id"] for w in rania.all("/widgets") if w["type"] == "bar")
    b = rania.ok("POST", f"{path}/pages/{page}/widgets", json={
        "widget": bar, "size": "wide", "ownFilters": {"company": "Development"}})
    tile = b["pages"][0]["widgets"][2]
    assert (tile["size"], tile["ownFilters"], b["version"]) == ("wide", {"company": "Development"}, 2)
    one = f"{path}/pages/{page}/widgets/{tile['id']}"
    b = rania.ok("PATCH", one, version=2, json={"move": -1})
    assert widgets(b) == ["w-free-cash", bar, "w-ar-open"]
    assert [t["position"] for t in b["pages"][0]["widgets"]] == [0, 1, 2]
    b = rania.ok("PATCH", one, version=3, json={"size": "half"})
    rania.refused("PATCH", one, "invalid", version=4, json={"size": "kpi"})
    rania.refused("PATCH", f"{path}/pages/{page}/widgets/{ids(b)[0]}", "invalid", version=4, json={"move": -1})
    assert rania.ok("DELETE", one, version=4)["type"] == "widget_ref"
    assert widgets(rania.ok("GET", path)) == ["w-free-cash", "w-ar-open"]
    b = rania.ok("POST", f"{path}/widgets/{tile['id']}:restore")
    assert widgets(b) == ["w-free-cash", bar, "w-ar-open"] and b["pages"][0]["widgets"][1]["size"] == "half"
    rania.refused("POST", f"{path}/widgets/{tile['id']}:restore", "not_found")
    rania.refused("POST", f"{path}/pages/{page}/widgets", "not_found", json={"widget": "w-none"})
    assert audited(tile["id"]) == ["widget.added", "widget.moved", "widget.resized", "widget_ref.deleted",
                                   "widget_ref.restored"]


def test_a_tile_whose_page_is_gone_comes_back_on_the_first_page(person):
    rania = person("rania")
    b = rania.board()
    path = f"/boards/{b['id']}"
    b = rania.ok("POST", path + "/pages", version=1, json={"name": "More"})
    more = b["pages"][1]["id"]
    b = rania.ok("POST", f"{path}/pages/{more}/widgets", json={"widget": "w-ap-open"})
    tile = ids(b, 1)[0]
    rania.ok("DELETE", f"{path}/pages/{more}/widgets/{tile}", version=3)
    rania.ok("DELETE", f"{path}/pages/{more}", version=4)
    b = rania.ok("POST", f"{path}/widgets/{tile}:restore")
    assert widgets(b) == ["w-free-cash", "w-ar-open", "w-ap-open"]


def test_applying_a_shape_adds_changes_and_removes(person, audited):
    rania = person("rania")
    b = rania.board()
    path, page = f"/boards/{b['id']}", b["pages"][0]["id"]
    b = rania.ok("POST", path + ":apply", version=1, json={"page": page, "changes": [
        {"kind": "add", "widget": "w-ap-open", "text": "x", "route": "certified"},
        {"kind": "change", "widget": "w-cash-balance", "replaces": "w-free-cash"},
        {"kind": "remove", "widget": "w-ar-open"}]})
    assert widgets(b) == ["w-cash-balance", "w-ap-open"] and b["version"] == 2
    assert audited(b["id"])[-1] == "board.shaped"
    rania.refused("POST", path + ":apply", "not_found", version=2, json={
        "page": page, "changes": [{"kind": "add", "widget": "bt-none"}]})


# -- finance views ---------------------------------------------------------------------------------------
def test_the_nine_finance_views_are_boards_that_open_the_finance_screens(person):
    views = [b for b in person("rania").all("/boards") if b.get("standard")]
    assert len(views) == 9 and all(v["locked"] and v["pages"][0]["widgets"] for v in views)
    assert {v["opens"] for v in views} >= {"/data/finance/receivables", "/data/finance/cash_and_bank"}
    hana = [b["id"] for b in person("hana").all("/boards") if b.get("standard")]
    assert "view-receivables" in hana
    assert [b for b in person("yousef").all("/boards") if b.get("standard")] == []       # no finance level
    person("yousef").refused("GET", "/boards/view-receivables", "not_found")


def test_a_finance_view_is_followed_and_duplicated_but_not_changed(person):
    rania = person("rania")
    assert rania.ok("POST", "/boards/view-receivables:follow")["following"] is True
    rania.refused("PATCH", "/boards/view-receivables", "not_owner", version=1, json={"title": "Mine"})
    rania.refused("DELETE", "/boards/view-receivables", "not_owner", version=1)
    mine = rania.ok("POST", "/boards/view-receivables:duplicate")
    assert mine["owner"] == "rania" and len(widgets(mine)) > 5


@pytest.mark.parametrize("path", ["/boards", "/templates", "/boards/deleted"])
def test_databoards_need_the_part(person, path):
    person("nadia").refused("GET", path, "forbidden")          # admin and sources only
    assert person("yousef").ok("GET", path) is not None


# -- rows --------------------------------------------------------------------------------------------------
def a_table(who, measure):
    for w in who.all("/widgets"):
        if w["type"] == "table" and w["kpi"] == measure and w["visible"]:
            data = who.ok("GET", f"/widgets/{w['id']}/data")
            if data["rows"]:
                yield w, data


def test_a_row_opens_the_records_behind_it_and_they_add_up_to_it(person):
    rania = person("rania")
    tried = 0
    for w, data in a_table(rania, "AR_OPEN"):
        row = data["rows"][0]
        name = str(row[data["rowKey"]])
        answer = rania.call("GET", f"/widgets/{w['id']}/rows/{name}/transactions")
        if answer.status_code != 200:
            continue
        tried += 1
        drill = answer.json()
        assert drill["row"] == name and drill["lines"] and drill["slice"]
        assert all(line["source"] and line["line"] for line in drill["lines"])
        if drill["total"] == len(drill["lines"]) and "ar_open" in row:
            assert round(sum(line["amount"] for line in drill["lines"]), 2) == round(row["ar_open"], 2)
    assert tried >= 2
    rania.refused("GET", f"/widgets/{w['id']}/rows/Nobody/transactions", "not_found")
    rania.refused("GET", "/widgets/w-ar-open/rows/Group/transactions", "not_found")


def test_a_row_stays_closed_to_somebody_without_its_figures(person):
    w, data = next(a_table(person("rania"), "AR_OPEN"))
    name = data["rows"][0][data["rowKey"]]
    person("yousef").refused("GET", f"/widgets/{w['id']}/rows/{name}/transactions", "out_of_scope")


def test_a_template_for_one_business_shows_that_business_and_says_so(person):
    """Six business templates have a revenue figure. Each board draws its own business's, named after it."""
    rania, read = person("rania"), {}
    own = {t["id"]: {w["id"]: w for w in t["own"]} for t in rania.all("/templates") if "own" in t}
    for template, business in (("business_construction", "Construction"), ("business_hospitality", "Hospitality")):
        b = rania.ok("POST", "/boards:from-template", json={"template": template})
        tile = next(t for t in b["pages"][0]["widgets"] if t["title"].startswith("Revenue, "))
        assert tile["title"] == own[template][tile["widget"]]["title"] == f"Revenue, {business}"
        figure = rania.ok("GET", f"/widgets/{tile['widget']}/data")["figure"]
        assert figure["slice"] == business
        read[business] = figure["value"]
        # The same as the group's figure narrowed to that business, in the same period.
        same = {"params": {"period": "last_month"}}
        narrowed = rania.ok("GET", "/widgets/w-revenue/data", params={"period": "last_month", "company": business})
        assert rania.ok("GET", f"/widgets/{tile['widget']}/data", **same)["figure"]["value"] == narrowed["figure"][
            "value"]
    assert read["Construction"] != read["Hospitality"]
    # The level is the reader's at that business: Hana's receivables are Development's.
    hana = person("hana")
    hana.refused("GET", "/widgets/tt-business-trading-ar-overdue/data", "out_of_scope")
    assert hana.ok("GET", "/widgets/tt-business-development-ar-overdue/data")["figure"]["value"] is not None


def test_every_cut_tile_draws_and_is_named_after_its_cut(person):
    from app.modules.boards import tiles

    rania = person("rania")
    cut = tiles.cut_tiles()
    assert len(cut) > 30 and all(not (w["spec"].get("place") and w["request"]["slice"] not in w["title"])
                                 for w in cut.values())
    failed = {i: rania.call("GET", f"/widgets/{i}/data").json() for i in cut
              if rania.call("GET", f"/widgets/{i}/data").status_code != 200}
    assert not failed
