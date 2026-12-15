"""Search finds by name what this person may open, and says nothing of what they may not."""

import pytest

from app.modules.search.service import score


def found(person, words):
    return {(i["type"], i["title"]) for i in person.ok("GET", "/search", params={"q": words})["items"]}


def test_it_finds_a_board_a_lens_a_kpi_and_a_finance_view_by_name(person):
    me = person("rania")
    me.board("Salma's cash watch")
    assert ("board", "Salma's cash watch") in found(me, "cash wat")
    assert ("kpi", "Days sales outstanding") in found(me, "DSO")
    assert any(t == "lens" for t, _ in found(me, me.ok("GET", "/lenses")["items"][0]["name"][:8]))
    assert any(t == "board" for t, _ in found(me, me.ok("GET", "/boards")["items"][-1]["title"]))


def test_a_signal_is_found_by_who_may_read_it(person, loads):
    from sqlalchemy import text

    from app.db import engine

    me = person("rania")
    lens = me.ok("GET", "/lenses")["items"][0]["id"]
    with engine().begin() as conn:
        conn.execute(text("""INSERT INTO di.lens_signals(lens_id, fingerprint, kpi, slice, measures, headline, severity, since,
                                                         first_publication_id, last_publication_id)
                             VALUES(:l, 'f', 'FREE_CASH', 'Group', '["FREE_CASH"]', 'Free cash keeps falling', 2, now(), :p, :p)"""),
                     {"l": lens, "p": loads[-1]["id"]})
    assert ("signal", "Free cash keeps falling") in found(me, "keeps falling")
    for who in ("hana", "yousef"):          # she reads receivables, and the group is not hers; he holds no lens
        assert not found(person(who), "keeps falling")


def test_somebody_elses_board_never_appears_not_even_as_a_count(person):
    person("rania").board("Very private plan")
    answer = person("hana").ok("GET", "/search", params={"q": "Very private"})
    assert answer == {"items": [], "next": None}


def test_a_figure_outside_their_access_is_not_listed(person):
    assert ("kpi", "Free cash") in found(person("rania"), "free cash")
    assert not [t for t, _ in found(person("yousef"), "free cash") if t == "kpi"]


def test_a_module_they_do_not_hold_answers_nothing(person):
    lens = person("rania").ok("GET", "/lenses")["items"][0]["name"]
    assert not [t for t, _ in found(person("yousef"), lens) if t == "lens"]


def test_a_room_is_found_by_its_members_only(person, monkeypatch):
    """Rooms answers for itself (rooms.search); here is that it is asked as the person, and only with the part."""
    import app.modules.search.service as service

    asked = []

    def rooms(actor, words, limit):
        asked.append(actor.id)
        return [{"id": "rm-1", "title": "Collections at Treppan Tower", "state": "open"}]

    real = service.lazy
    monkeypatch.setattr(service, "lazy", lambda path, name: rooms if path.endswith("rooms.service") else real(path, name))
    assert ("room", "Collections at Treppan Tower") in found(person("rania"), "collections")
    assert not [t for t, _ in found(person("yousef"), "collections") if t == "room"]
    assert asked == ["rania"]


def test_one_module_that_cannot_answer_does_not_stop_the_others(person, monkeypatch):
    import app.modules.search.service as service
    from app.platform.errors import DataError

    def down(actor, words):
        raise DataError("data_unavailable")
        yield

    monkeypatch.setitem(service.SOURCES, "lens", down)
    assert ("kpi", "Free cash") in found(person("rania"), "free cash")


@pytest.mark.parametrize("words", ["", " ", "a", "%", "'; drop table", "zzzz"])
def test_words_that_name_nothing_find_nothing(person, words):
    assert person("rania").ok("GET", "/search", params={"q": words})["items"] == []


def test_a_title_that_starts_with_the_words_comes_first():
    assert score("cash", "Cash balance") > score("cash", "Free cash") > score("cash fr", "Free cash flow") == 1 > score("x", "Cash")
    assert score("tréppan", "Treppan Tower") == 3
