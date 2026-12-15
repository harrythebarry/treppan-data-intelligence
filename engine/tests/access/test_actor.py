"""From a Brain person token to an actor: scope from mappings, levels and parts from role grants.
The people and their positions are devbrain's (brain-side/devbrain/seed.yaml)."""

from app.platform.actor import ScopeGrant
from tests.access.conftest import as_brain
from tests.conftest import person_headers

P, D = "/api/v1", "/api/data/v1"
DEV_PROJECTS = ["Hatimi Residences", "Lake Central", "London Residences", "Maimoon Gardens",
                "Treppan Living Prive", "Treppan Serenique Residences", "Treppan Tower"]


def businesses(anonymous, who):
    path = P + "/filters"
    response = anonymous.get(path, headers=as_brain(who, "GET", path))
    assert response.status_code == 200, response.text
    return response.json()


def me(anonymous, who, **overrides):
    path = D + "/access/me"
    response = anonymous.get(path, headers=as_brain(who, "GET", path, **overrides))
    assert response.status_code == 200, response.text
    return response.json()


def test_a_person_at_one_company_sees_only_that_companys_rows(anonymous):
    body = businesses(anonymous, "hana")
    assert body["businesses"] == ["Development"]
    assert {p["label"] for p in body["projects"]} == set(DEV_PROJECTS)
    access = me(anonymous, "hana")
    assert access["scope"] == [{"business": "Development", "projects": None}]
    assert access["role"]["levels"]["receivables"] == "export"
    assert access["role"]["levels"]["cash"] == "none"


def test_the_group_sees_every_business_and_a_project_lead_only_their_project(anonymous):
    assert len(businesses(anonymous, "rania")["businesses"]) == 6
    lead = businesses(anonymous, "layla")
    assert lead["businesses"] == ["Development"]
    assert [p["label"] for p in lead["projects"]] == ["Treppan Tower"]
    head = businesses(anonymous, "karim")
    assert sorted(p["label"] for p in head["projects"]) == DEV_PROJECTS


def test_a_role_held_wider_than_its_reach_or_unknown_or_unmapped_grants_nothing(anonymous):
    wide = me(anonymous, "hana", pos=[{"role": "recv", "at": "group", "ref": None}])
    assert wide["scope"] == [] and wide["role"]["levels"]["receivables"] == "none"
    unknown = me(anonymous, "hana", pos=[{"role": "auditor", "at": "group", "ref": None}])
    assert unknown["scope"] == [] and set(unknown["role"]["levels"].values()) == {"none"}
    unmapped = me(anonymous, "hana", pos=[{"role": "recv", "at": "company", "ref": "co-elsewhere"}])
    assert unmapped["scope"] == []
    path = P + "/filters"
    body = anonymous.get(path, headers=as_brain(
        "hana", "GET", path, pos=[{"role": "recv", "at": "company", "ref": "co-elsewhere"}])).json()
    assert body["businesses"] == [] and body["projects"] == []


def test_levels_are_the_highest_among_the_roles_held_and_parts_come_from_roles_or_permissions(
        anonymous):
    both = me(anonymous, "hana", pos=[{"role": "recv", "at": "company", "ref": "co-development"},
                                      {"role": "ceo", "at": "group", "ref": None}], perms=[])
    assert both["scope"] == "*"
    assert both["role"]["levels"]["receivables"] == "export"   # recv
    assert both["role"]["levels"]["cash"] == "view"            # ceo
    assert both["role"]["parts"]["publish"] is True            # the ceo role grants it
    assert both["role"]["parts"]["admin"] is False
    nadia = me(anonymous, "nadia")
    assert nadia["role"]["parts"]["admin"] is True and nadia["role"]["sources"] is True
    assert set(nadia["role"]["levels"].values()) == {"none"}
    by_permission = me(anonymous, "yousef", perms=["data.kpis:certify"])
    assert by_permission["role"]["certify"] is True and by_permission["role"]["parts"]["boards"]


def test_a_person_with_no_finance_level_sees_no_figure(anonymous):
    path = D + "/figures"
    for who in ("yousef", "daniel", "nadia"):
        refused = anonymous.get(path, params={"kpi": "FREE_CASH"},
                                headers=as_brain(who, "GET", path))
        assert refused.status_code == 403 and refused.json()["code"] == "out_of_scope"


def test_the_builder_is_the_kernel_hook_and_dev_personas_keep_their_seeded_access(client):
    from app.modules.access.service import build
    from app.platform.people import Identity, dev_identity

    assert build(dev_identity("hospitality_head")).scope == (ScopeGrant("Hospitality", None),)
    token = build(Identity.from_claims({"sub": "hana", "pos": [
        {"role": "recv", "at": "company", "ref": "co-development"}]}))
    assert token.scope == (ScopeGrant("Development", None),)
    assert token.at_least("receivables", "export") and not token.at_least("cash", "tracked")


def test_a_job_rebuilds_the_person_through_the_same_roles_and_mappings(client):
    from app.platform import people

    people.set_people_source(lambda pid: {"id": pid, "name": "Hana", "perms": [], "positions": [
        {"role": "recv", "at": "company", "ref": "co-development"}]})
    try:
        actor = people.actor_for_person("brain-hana")
    finally:
        people.set_people_source(None)
    assert actor.scope == (ScopeGrant("Development", None),)
    assert actor.level("receivables") == "export"


def test_who_signed_in_is_recorded_with_ids_only(client, anonymous):
    me(anonymous, "hana")
    path = D + "/access/people"
    listed = client.get(path)  # the CFO persona (dev sign-in) may list people
    assert listed.status_code == 200
    hana = next(p for p in listed.json()["items"] if p["id"] == "hana")
    assert hana == {"id": "hana", "name": "Hana Qureshi", "initials": "HQ", "title": "Receivables",
                    "color": hana["color"]}
    assert set(hana) == {"id", "name", "initials", "title", "color"}


def test_no_token_and_no_dev_header_is_refused(anonymous):
    assert anonymous.get(D + "/access/me").status_code == 401
    bad = person_headers("hana", "GET", D + "/access/roles")   # token for another path
    assert anonymous.get(D + "/access/me", headers=bad).status_code == 401


def test_a_job_for_a_person_keeps_and_uses_the_name_from_their_sign_in(client):
    """Regression: Brain's answer for a job has positions and no name, and it blanked the stored one."""
    from types import SimpleNamespace

    from app.modules.access.service import build, known_people
    from app.platform import people
    from app.platform.actor import Position
    from app.platform.people import Identity

    positions = [{"role": "recv", "at": "company", "ref": "co-development"}]
    build(Identity.from_claims({"sub": "brain-hana", "name": "Hana Qureshi", "title": "Receivables",
                                "pos": positions}))
    people.set_people_source(lambda pid: SimpleNamespace(
        active=True, perms=(), positions=(Position("recv", "company", "co-development"),)))
    try:
        actor = people.actor_for_person("brain-hana")
    finally:
        people.set_people_source(None)
    assert (actor.name, actor.title) == ("Hana Qureshi", "Receivables")
    assert actor.at_least("receivables", "export")
    stored = next(p for p in known_people() if p["id"] == "brain-hana")
    assert (stored["name"], stored["title"]) == ("Hana Qureshi", "Receivables")
    # A new name from a sign-in still replaces it.
    build(Identity.from_claims({"sub": "brain-hana", "name": "Hana Q. Khan", "pos": positions}))
    assert next(p for p in known_people() if p["id"] == "brain-hana")["name"] == "Hana Q. Khan"


def test_a_person_who_never_opened_the_app_is_named_by_brain(client):
    from app.brain import BrainUnavailable, Person, set_brain
    from app.modules.access.service import build, known_people
    from app.platform.actor import Position
    from app.platform.people import Identity

    class Brain:
        def people(self, ids):
            if ids == ["brain-new"]:
                return [Person(id="brain-new", name="Noor Said", title="Analyst")]
            raise BrainUnavailable("down")

    def job(person_id):
        return build(Identity(id=person_id, name="", title="", perms=frozenset(), source="job",
                              positions=(Position("emp", "company", "co-development"),)))

    before = set_brain(Brain())  # type: ignore[arg-type]
    try:
        assert job("brain-new").name == "Noor Said"
        assert job("brain-other").name == ""        # Brain is down: the job still runs
    finally:
        set_brain(before)
    assert next(p for p in known_people() if p["id"] == "brain-new")["name"] == "Noor Said"
