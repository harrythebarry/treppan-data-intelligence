"""Tiles a module serves that are not in the library are read with the reader's access, like any other."""

import pytest

from app.modules.figures import service
from tests.access.conftest import as_brain

D = "/api/data/v1"
TILE = {"type": "kpi", "title": "Our cash", "kpi": "FREE_CASH", "route": "certified", "domain": "cash",
        "request": {"kpi": "FREE_CASH", "slice": "Group"},
        "spec": {"kind": "tile", "element": {"measure": "FREE_CASH"}}}


@pytest.fixture(autouse=True)
def source(monkeypatch):
    monkeypatch.setattr(service, "_widget_sources", {})
    service.register_widgets("bt-", lambda actor, id_: TILE if id_ == "bt-1" else None)


def get(anonymous, who, path, **params):
    return anonymous.get(D + path, headers=as_brain(who, "GET", D + path), params=params)


def test_the_person_whose_role_opens_cash_reads_the_tile(anonymous, loads):
    assert get(anonymous, "rania", "/widgets/bt-1").json()["visible"] is True
    body = get(anonymous, "rania", "/widgets/bt-1/data").json()
    assert body["figure"]["value"] == get(anonymous, "rania", "/figures", kpi="FREE_CASH").json()["value"]


def test_a_person_without_cash_gets_the_definition_closed_and_no_figure(anonymous, loads):
    assert get(anonymous, "hana", "/widgets/bt-1").json()["visible"] is False
    answer = get(anonymous, "hana", "/widgets/bt-1/data")
    assert answer.status_code == 403 and "value" not in answer.text


def test_a_tile_the_source_does_not_give_the_person_is_not_found(anonymous, loads):
    assert get(anonymous, "rania", "/widgets/bt-2").status_code == 404


@pytest.mark.parametrize("prefix", ["bt", "bt-x-", "w-", "w-tracked-"])
def test_a_prefix_that_overlaps_another_is_refused(prefix):
    with pytest.raises(ValueError):
        service.register_widgets(prefix, lambda actor, id_: None)
