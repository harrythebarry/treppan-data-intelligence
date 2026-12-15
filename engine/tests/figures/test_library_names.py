"""A tile of one business never reads, or is stored, as another's or as the group's."""

from sqlalchemy import text

from app.db import all_rows, engine
from app.domain import registry_model
from app.modules.figures import widgets
from tests.access.conftest import as_brain

D = "/api/data/v1"


def test_no_two_filters_share_an_id_or_a_title():
    model, wanted = registry_model(), set()
    for raw in (*model.dashboards.values(), *model.templates.values()):
        for tile in (t for s in raw.get("sections", []) for t in s.get("tiles", []) if t.get("filters")):
            if tile["measure"] in model.measures:
                wanted.add((tile["measure"], str(tile["filters"])))
    kept = [w for w in widgets.library(model) if w["type"] == "kpi" and w["spec"]["element"].get("filters")]
    assert {(w["kpi"], str(w["spec"]["element"]["filters"])) for w in kept} == wanted
    titles = {}
    for w in widgets.library(model):
        if w["type"] == "kpi":
            titles.setdefault(w["title"], set()).add(str(w["spec"]["element"].get("filters")))
    assert all(len(cuts) == 1 for cuts in titles.values())


def test_a_widget_cut_to_one_business_says_so():
    for w in widgets.library():
        place = (w["spec"]["element"].get("filters") or {}).get("business") or []
        if len(place) == 1:
            assert place[0].lower() in w["title"].lower(), w["id"]


def shown(client):
    body = client.get(D + "/widgets", params={"limit": 200}).json()
    items = body["items"]
    while body.get("next"):
        body = client.get(D + "/widgets", params={"limit": 200, "cursor": body["next"]}).json()
        items += body["items"]
    return {w["id"]: w["title"] for w in items}


def data(anonymous, who, widget_id):
    path = f"{D}/widgets/{widget_id}/data"
    return anonymous.get(path, headers=as_brain(who, "GET", path))


def test_one_businesss_tile_shows_that_businesss_figure_and_only_to_those_who_open_it(anonymous, loads):
    path, seen = D + "/figures", set()
    for name in ("Hospitality", "Construction"):
        widget_id = f"w-revenue-{name.lower()}"
        fig = data(anonymous, "rania", widget_id).json()["figure"]
        period = widgets.stored_widget(widget_id)["spec"]["element"]["period"]
        alone = anonymous.get(path, headers=as_brain("rania", "GET", path), params={
            "kpi": "REVENUE", "slice": name, "period": period}).json()
        assert (fig["slice"], fig["period"], fig["value"]) == (name, alone["period"], alone["value"])
        seen.add(fig["value"])
    assert len(seen) == 2 and None not in seen
    assert data(anonymous, "rania", "w-ar-overdue-facilities-management").status_code == 200
    assert data(anonymous, "hana", "w-ar-overdue-facilities-management").status_code == 403


def test_the_stored_library_follows_a_changed_definition(client, monkeypatch):
    client.get(D + "/widgets")
    with engine("admin").begin() as conn:
        conn.execute(text("UPDATE di.figures_widgets SET title='Old name' WHERE id='w-free-cash'"))
    monkeypatch.setattr(widgets, "_checked", {})
    monkeypatch.setattr(widgets, "library_version", lambda: "another")
    real = widgets.library()
    monkeypatch.setattr(widgets, "library", lambda model=None: [w for w in real if w["id"] != "w-dso"])
    ids = shown(client)
    assert ids["w-free-cash"] == "Free cash" and "w-dso" not in ids
    gone = all_rows("SELECT deleted_at FROM di.figures_widgets WHERE id='w-dso'")
    assert gone[0]["deleted_at"] is not None
    monkeypatch.undo()
    widgets._checked.clear()
    assert "w-dso" in shown(client)
