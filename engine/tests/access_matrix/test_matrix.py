"""Every route of the engine, for every role. The list of routes is the app's own, so a route added without a row fails
here; the rows are the product's answers, so a role that starts to read more, or less, fails here too.

The rows alone could be written again without being read. The rules below are told apart from them: each says what must
hold for a role whatever the file says."""

import os

import pytest

import tests.access.test_every_route as every_route
from app.platform.routes import undeclared
from tests.access_matrix.calls import READS, changes, live, saved, table
from tests.access_matrix.people import CFO, NOBODY, PREVIEW, ROLES, STRANGER, headers_for
from tests.access_matrix.write import PAGE, page, write

AGAIN = "run `uv run python -m tests.access_matrix.write` and read what changed"
CERTIFIES = ("POST /api/data/v1/boards/{board_id}:certify",)        # boards opens it, and the handler asks for certify too
WHOLE_GROUP = ("cfo", "ceo", "fc")


@pytest.fixture
def objects(monkeypatch, request, stub_brain):
    """One of everything that can hold a figure, the CFO's; the room is the finance manager's, with the CFO in it."""
    from tests.access.routes import rooms

    monkeypatch.setattr(every_route, "ME", CFO)
    store = rooms.store
    monkeypatch.setattr(rooms, "store", lambda conn, owner, **more: store(conn, owner="omar", **more))
    stored = request.getfixturevalue("stored")
    return {**stored, "load_id": str(request.getfixturevalue("loads")[-1]["id"])}


def test_every_route_has_a_row_and_says_what_it_needs():
    from app.main import app

    rows, served = saved(), {f"{m} {p}": needs for m, p, needs in live()}
    assert undeclared(app) == []
    assert sorted(set(served) - set(rows)) == [], f"a route without a row: {AGAIN}"
    assert sorted(set(rows) - set(served)) == [], f"a row for a route that is gone: {AGAIN}"
    assert {k: r["needs"] for k, r in rows.items()} == served, f"a route needs something else now: {AGAIN}"


def test_the_page_is_the_rows():
    assert PAGE.read_text(encoding="utf-8") == page(saved()), AGAIN


def test_the_rows_are_what_the_product_answers(anonymous, objects):
    rows, _ = table(anonymous, objects)
    broken = [(k, r) for k, r in rows.items() for role in ROLES if r[role] == "error"]
    assert broken == []
    if os.environ.get("WRITE_ACCESS_MATRIX"):
        write(rows)
    held = saved()
    changed = [f"{key}: {role} was {held[key][role]}, is {row[role]}" for key, row in rows.items() if key in held
               for role in ROLES if held[key][role] != row[role]]
    assert changed == [], AGAIN


# -- what must hold, whatever the rows say --------------------------------------------------------------------------
def words(role):
    return {key: row[role] for key, row in saved().items()}


def test_nobody_gets_anything_but_what_is_public():
    for key, word in words(NOBODY).items():
        assert (word != "no") is (saved()[key]["needs"] == "public"), key


def test_no_person_reaches_brains_own_routes():
    for key, row in saved().items():
        if " /internal/" in key:
            assert {row[r] for r in ROLES} == {"no"}, key


def test_a_preview_changes_nothing_and_reads_no_more_than_the_viewer_or_the_role():
    """The role is the head of department's. What was refused to the viewer, or is refused to the role, is refused."""
    previewed, viewer, role = words(PREVIEW), words("cfo"), words("hod")
    for key, word in previewed.items():
        changed = changes(*key.split(" ")) and saved()[key]["needs"] != "public"
        if changed or "no" in (viewer[key], role[key]):
            assert word == "no", key
    assert previewed["GET /api/data/v1/figures"] == "no" and previewed["GET /api/data/v1/boards"] in ("yes", "cut")


def test_a_part_is_what_opens_a_route_that_needs_one(anonymous):
    """The parts are read from /access/me, as the app reads them, and not from the rows."""
    me = "/api/data/v1/access/me"
    parts = {}
    for role in ROLES:
        if role != NOBODY:
            answer = anonymous.get(me, headers=headers_for(role, "GET", me))
            assert answer.status_code == 200, (role, answer.text)
            said = answer.json()["role"]
            parts[role] = {p for p, on in {**said["parts"], **{k: said[k] for k in ("certify", "sources")}}.items() if on}
    checked = 0
    for key, row in saved().items():
        if not row["needs"].startswith("part:"):
            continue
        wanted = set(row["needs"].removeprefix("part:").split("|"))
        more = {"certify"} if key in CERTIFIES else set()
        for role, held in parts.items():
            checked += 1
            if not wanted & held:
                assert row[role] == "no", (key, role, held)
            elif more - held:
                assert row[role] == "no", (key, role, held)
            elif changes(*key.split(" ")) and role != PREVIEW:
                assert row[role] == "yes", (key, role, held)
    assert checked > 900


def test_somebody_with_no_position_reads_no_figure_and_nothing_of_anybody():
    """Signed in and nothing more: no figure route, and no object of the CFO's."""
    asked = words(STRANGER)
    for key in ("GET /api/data/v1/figures", "GET /api/data/v1/figures/transactions", "POST /api/v1/metrics/query",
                "POST /api/v1/drill", "POST /api/v1/elements/render", "GET /api/data/v1/widgets/{widget_id}/data"):
        assert asked[key] == "no", key
    for key, word in asked.items():
        method, path = key.split(" ")
        if method == "GET" and path.endswith("_id}") and saved()[key]["cfo"] == "yes" and "kpi_id" not in path \
                and "widget" not in path and "template" not in path:
            assert word in ("none", "no"), key


def test_a_figure_of_the_group_is_the_same_only_for_those_who_see_the_group():
    """Each of these answers the CFO with the group's figures. Nobody else with a smaller place gets the same answer."""
    figures = ["GET /api/data/v1/figures", "GET /api/data/v1/widgets/{widget_id}/data", "POST /api/v1/metrics/query",
               "GET /api/v1/dashboards/standard/{template_id}", "POST /api/v1/elements/render", "POST /api/v1/drill",
               "GET /api/data/v1/evidence/figure", "GET /api/v1/findings", "GET /api/data/v1/signals",
               "GET /api/data/v1/figures/transactions", "GET /api/data/v1/home/summary"]
    for key in figures:
        row = saved()[key]
        assert row["cfo"] == "yes", key
        assert {row[r] for r in ROLES if r not in WHOLE_GROUP} <= {"cut", "no", "none"}, (key, row)
    assert {p for p in READS if f"POST {p}" not in saved()} == set()
