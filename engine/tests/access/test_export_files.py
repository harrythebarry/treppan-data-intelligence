"""What an exported file says to whoever it is passed on to."""

from __future__ import annotations

from app.platform.actor import DOMAINS, Actor, ScopeGrant, system_actor
from app.reports import CLOSED, covers_text, figures_table, tile_view


def person(opens):
    levels = {d: ("export" if d in opens else "none") for d in DOMAINS}
    return Actor(id="p", name="P", title="", kind="person", positions=(), scope="*", levels=levels, parts=frozenset(),
                 perms=frozenset(), opens={d: {"export": rows} for d, rows in opens.items()})


def test_a_whole_group_export_says_nothing_about_coverage():
    assert covers_text(person({d: "*" for d in DOMAINS})) is None
    assert covers_text(system_actor("system:schedule")) is None


def test_an_export_for_one_company_names_the_company_it_covers():
    assert covers_text(person({"receivables": (ScopeGrant("Development", None),)})) == "Only Development"


def test_an_export_for_one_project_names_the_project():
    covers = covers_text(person({"projects": (ScopeGrant("Development", ("TRT",)),)}))
    assert covers == "Only Development (projects TRT)"


def test_a_mixed_export_says_so():
    covers = covers_text(person({"cash": "*", "receivables": (ScopeGrant("Trading", None),)}))
    assert "Trading" in covers and "whole group for some figures" in covers


def test_a_closed_figure_is_written_as_outside_the_persons_access_not_as_missing():
    tile = {"label": "Cash", "closed": {"reason": "out_of_scope"}, "value": None, "signoff": {"label": "Reconciled"}}
    assert tile_view(tile)["value"] == CLOSED and tile_view(tile)["signoff"] is None
    rows, _ = figures_table([tile])
    assert rows == [{"figure": "Cash", "signoff": CLOSED}]
