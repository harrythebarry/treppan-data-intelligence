"""Home: what waits and what is followed, cut to the person, at most five daily items in rank
order, and no figure in any words."""

import pytest

from app.modules.home import service
from app.platform.outbox import has_figure
from tests.access.conftest import as_brain
from tests.figures.test_figures import dec, oracle, raise_task  # noqa: F401

D = "/api/data/v1/home"


def get(anonymous, who, part):
    path = f"{D}/{part}"
    answer = anonymous.get(path, headers=as_brain(who, "GET", path))
    assert answer.status_code == 200, answer.text
    return answer.json()


@pytest.fixture
def registries():
    """Sources a test registers are taken out again."""
    kept = [service._modules, service._followed, service._needs, service._daily, service._counts]
    before = [dict(r) for r in kept]
    yield service
    for registry, was in zip(kept, before, strict=True):
        registry.clear()
        registry.update(was)


def test_the_summary_counts_every_measure_once_and_its_headline_equals_the_oracle(
        anonymous, oracle):  # noqa: F811
    from app.domain import registry_model

    body = get(anonymous, "rania", "summary")
    assert body["certified"] + body["underReview"] + body["awaiting"] == len(
        registry_model().measures)
    assert body["headline"]["kpi"] == "FREE_CASH"
    assert dec(body["headline"]["value"]) == oracle.value("FREE_CASH", period="year_to_date")
    assert set(body["modules"]) == {"boards", "lens", "rooms", "evidence"}
    assert body["load"]["label"]


def test_a_person_without_the_cash_domain_gets_no_headline(anonymous):
    for who in ("hana", "layla", "yousef", "nadia"):
        assert "headline" not in get(anonymous, who, "summary")


def test_followed_holds_only_widgets_the_person_can_open_and_their_tracked_figures_first(
        anonymous):
    assert len(get(anonymous, "rania", "followed")) == 6
    for who in ("rania", "hana", "layla"):
        for widget in get(anonymous, who, "followed"):
            path = f"/api/data/v1/widgets/{widget}/data"
            assert anonymous.get(path, headers=as_brain(who, "GET", path)).status_code == 200
    assert get(anonymous, "layla", "followed") == []
    task = raise_task("layla", "COLLECTIONS_VS_PLAN", "TRT")
    assert get(anonymous, "layla", "followed") == [f"w-tracked-{task}"]


def test_daily_is_at_most_five_ranked_by_severity_then_by_who_can_act(anonymous, registries):
    def source(actor):
        item = {"kind": "Signal", "tone": "red", "text": "Collections slipped", "to": "/data/lens"}
        return [{**item, "id": f"s{i}", "severity": i % 3, "canAct": i % 2 == 0}
                for i in range(9)]

    registries.register_daily("test", source)
    items = [i["id"] for i in get(anonymous, "yousef", "daily")]
    assert items == ["s0", "s6", "s3", "s4", "s1"]


def test_words_on_home_never_carry_a_figure(anonymous, registries):
    registries.register_needs("test", lambda actor: [
        {"id": "n1", "module": "rooms", "title": "Answer on AED 1,250,000 overdue",
         "detail": "Down 14.5%", "due": "Today", "urgent": False, "to": "/data/rooms"}])
    registries.register_module("rooms", lambda actor: {
        "count": 1, "label": "1 open", "headline": "Overdue reached AED 4.2m"})
    registries.register_daily("test", lambda actor: [
        {"id": "d1", "kind": "Signal", "tone": "red", "text": "Free cash fell to AED 9,000,000",
         "to": "/data/lens", "severity": 0, "canAct": True}])
    waiting = next(i for i in get(anonymous, "rania", "needs-you") if i["id"] == "n1")
    assert not has_figure(waiting["title"]) and not has_figure(waiting["detail"])
    assert not has_figure(get(anonymous, "rania", "summary")["modules"]["rooms"]["headline"])
    daily = next(i for i in get(anonymous, "rania", "daily") if i["id"] == "d1")
    assert not has_figure(daily["text"])


def test_only_somebody_who_signs_off_is_asked_to_and_only_for_what_they_see(anonymous):
    flagged = get(anonymous, "rania", "summary")["underReview"]
    asked = [i for i in get(anonymous, "rania", "needs-you") if i["id"].startswith("review-")]
    assert len(asked) == flagged
    for who in ("hana", "karim", "yousef", "nadia"):
        assert not [i for i in get(anonymous, who, "needs-you") if i["id"].startswith("review-")]
    assert all(i["to"].startswith("/data/finance") for i in asked)


def test_a_kpi_keeps_its_own_name_even_with_a_number_in_it(anonymous, monkeypatch):
    from app.domain import registry_model

    name = registry_model().measures["AR_OVERDUE_90"]["label"]
    assert has_figure(name)
    monkeypatch.setattr(service, "measure_states", lambda pub: {
        "AR_OVERDUE_90": {"state": "under_review", "label": "Under review"}})
    assert [i["text"] for i in get(anonymous, "rania", "daily")] == [
        f"{name} is under review on this load"]
    assert [i["title"] for i in get(anonymous, "rania", "needs-you")] == [
        f"Explain or sign off {name}"]


def test_home_needs_a_signed_in_person(anonymous):
    for part in ("summary", "followed", "needs-you", "daily"):
        assert anonymous.get(f"{D}/{part}").status_code == 401
