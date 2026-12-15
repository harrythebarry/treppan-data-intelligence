"""Parts and permissions on the engine API's closed routes, the actor hooks, preview as a role,
and jobs re-deriving a person's access when they run."""

import pytest

from app.config import settings
from app.platform import people
from app.platform.actor import DOMAINS, Actor, ScopeGrant
from tests.conftest import as_persona, person_headers

P = "/api/v1"


@pytest.fixture
def hooks():
    """The kernel's hooks, put back as the modules left them."""
    before = dict(people._hooks)
    yield people
    people._hooks.update(before)


def test_activating_a_load_needs_sources(client, loads):
    path = f"{P}/loads/{loads[-1]['id']}/activate"
    refused = client.post(path)
    assert refused.status_code == 403 and refused.json()["error"]["code"] == "forbidden"
    assert client.post(path, headers=as_persona("data_admin")).status_code == 200


def test_controls_and_source_changes_need_sources_or_certify(client):
    head = as_persona("hospitality_head")
    for path in ("/controls", "/watch"):
        assert client.get(P + path, headers=head).status_code == 403
        assert client.get(P + path).status_code == 200  # the CFO certifies
        assert client.get(P + path, headers=as_persona("data_admin")).status_code == 200
    explain = client.post(P + "/watch/999999/explain", headers=head)
    assert explain.status_code == 403
    assert client.post(P + "/watch/999999/explain").status_code == 404


def test_parts_come_from_brain_permissions_for_a_token_person(anonymous, monkeypatch):
    monkeypatch.setattr(settings(), "auth_mode", "brain")
    group = [{"role": "admin", "at": "group", "ref": None}]
    path = P + "/integrations/connectors"
    plain = person_headers("brain-x", "GET", path, pos=group)
    assert anonymous.get(path, headers=plain).status_code == 403
    allowed = person_headers("brain-x", "GET", path, pos=group,
                             perms=["data.connections:manage"])
    assert anonymous.get(path, headers=allowed).status_code == 200


def test_the_actor_builder_hook_decides_scope_levels_and_parts(anonymous, monkeypatch, hooks):
    monkeypatch.setattr(settings(), "auth_mode", "brain")

    def builder(identity):
        return Actor(id=identity.id, name=identity.name, title="", kind="person",
                     positions=identity.positions, scope=(ScopeGrant("Hospitality", None),),
                     levels={d: "view" for d in DOMAINS}, parts={"boards"})

    hooks.set_actor_builder(builder)
    company = [{"role": "gm", "at": "company", "ref": "brain-hospitality"}]
    body = anonymous.get(P + "/filters", headers=person_headers(
        "brain-gm", "GET", P + "/filters", pos=company)).json()
    assert body["businesses"] == ["Hospitality"]


def test_preview_is_for_administrators_and_refuses_writes(client, hooks):
    header = {"X-Data-Preview-As": "hospitality"}
    refused = client.get(P + "/me", headers=header)  # the CFO is not a Data administrator
    assert refused.status_code == 403
    admin = as_persona("data_admin") | header
    assert client.get(P + "/me", headers=admin).status_code == 404  # no preview builder yet

    def preview(actor, role_id):
        return Actor(id="ignored", name="", title="", kind="person",
                     scope=(ScopeGrant("Hospitality", None),), parts={"boards"})

    hooks.set_preview_builder(preview)
    shown = client.get(P + "/filters", headers=admin).json()
    assert shown["businesses"] == ["Hospitality"]
    me = client.get(P + "/me", headers=admin).json()["person"]
    assert me["id"] == "data_admin"
    write = client.post(P + "/pins", headers=admin, json={"title": "x", "kind": "tile",
                                                          "element": {"measure": "AR_OPEN"}})
    assert write.status_code == 403


def test_a_job_runs_as_its_person_with_access_derived_now(client, hooks, monkeypatch):
    from app.platform.people import actor_for_person

    assert actor_for_person("hospitality_head").scope == (ScopeGrant("Hospitality", None),)
    assert actor_for_person("system:lens").scope == "*"
    nobody = actor_for_person("brain-unknown")
    assert nobody.scope == () and not nobody.parts
    hooks.set_people_source(lambda pid: {"id": pid, "name": "Group person", "perms": [],
                                         "positions": [{"role": "cfo", "at": "group",
                                                        "ref": None}]})
    assert actor_for_person("brain-known").scope == "*"
    monkeypatch.setattr(settings(), "auth_mode", "brain")
    # In brain mode the dev seed is not consulted; Brain's answer is.
    assert actor_for_person("hospitality_head").scope == "*"
    # The Brain client's own answer type is accepted as it is; an inactive person has nothing.
    from app.brain.schemas import BrainPosition, Positions

    answers = {"active-p": Positions("active-p", True, (BrainPosition("cfo", "group", None),),
                                     frozenset({"data.kpis:certify"})),
               "left-p": Positions("left-p", False, (BrainPosition("cfo", "group", None),),
                                   frozenset())}
    hooks.set_people_source(answers.get)
    active = actor_for_person("active-p")
    assert active.scope == "*" and active.has("certify")
    assert actor_for_person("left-p").scope == ()
