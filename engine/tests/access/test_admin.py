"""Roles against domains, presets, grant changes with a reason, effective access, who can see a
domain, preview as a role, and the mappings, through the product API."""

from sqlalchemy import text

from app.db import engine
from tests.access.conftest import as_brain, devbrain

D = "/api/data/v1"


def call(anonymous, who, method, path, **kwargs):
    headers = as_brain(who, method, path) | kwargs.pop("headers", {})
    if method != "GET":
        headers["Idempotency-Key"] = kwargs.pop("key", f"k-{who}-{method}-{path}")
    return anonymous.request(method, path, headers=headers, **kwargs)


def audit_rows(action):
    with engine().connect() as conn:
        return [dict(r) for r in conn.execute(text(
            "SELECT * FROM di.audit WHERE action=:a ORDER BY id"), {"a": action}).mappings()]


def test_roles_are_the_presets_in_the_apps_shape_and_need_admin(anonymous):
    call(anonymous, "hana", "GET", D + "/access/me")
    roles = call(anonymous, "rania", "GET", D + "/access/roles").json()["items"]
    by_id = {r["id"]: r for r in roles}
    assert set(by_id) == {"cfo", "ceo", "fc", "recv", "hod", "lead", "emp", "data_admin"}
    recv = by_id["recv"]
    assert recv["scope"] == "company" and recv["people"] == ["hana"]
    assert recv["levels"] == {"cash": "none", "receivables": "export", "payables": "none",
                              "vat": "none", "close": "none", "projects": "tracked",
                              "sales": "view", "profit": "none", "work": "view"}
    assert set(recv["parts"]) == {"boards", "publish", "lens", "lensManage", "rooms", "evidence",
                                  "playbooks", "admin"}
    assert recv["certify"] is False and recv["sources"] is False
    for who in ("hana", "karim", "yousef"):
        refused = call(anonymous, who, "GET", D + "/access/roles")
        assert refused.status_code == 403 and refused.json()["code"] == "forbidden"
    presets = call(anonymous, "nadia", "GET", D + "/access/presets").json()
    assert [p["id"] for p in presets][:3] == ["cfo", "ceo", "fc"]


def test_changing_grants_needs_a_reason_is_audited_and_takes_effect_at_once(anonymous):
    path = D + "/access/roles/recv/grants"
    figure = D + "/figures"
    assert call(anonymous, "hana", "GET", figure, params={"kpi": "AR_OPEN"}).status_code == 200
    missing = call(anonymous, "rania", "PATCH", path, json={"levels": {"receivables": "view"}})
    assert missing.status_code == 422 and missing.json()["code"] == "needs_reason"
    bad = call(anonymous, "rania", "PATCH", path, key="k2",
               json={"levels": {"receivables": "all"}, "reason": "x"})
    assert bad.status_code == 422 and bad.json()["code"] == "invalid"
    changed = call(anonymous, "rania", "PATCH", path, key="k3",
                   json={"levels": {"receivables": "none"}, "parts": {"publish": True},
                         "controls": {"certify": True}, "reason": "Collections moved to treasury"})
    assert changed.status_code == 200, changed.text
    role = changed.json()
    assert role["levels"]["receivables"] == "none" and role["parts"]["publish"] and role["certify"]
    assert role["version"] == 2
    [event] = audit_rows("access.changed")
    assert event["actor"] == "rania" and event["reason"] == "Collections moved to treasury"
    assert event["before"]["levels"]["receivables"] == "export"
    assert event["after"]["levels"]["receivables"] == "none"
    refused = call(anonymous, "hana", "GET", figure, params={"kpi": "AR_OPEN"})
    assert refused.status_code == 403 and refused.json()["code"] == "out_of_scope"
    replay = call(anonymous, "rania", "PATCH", path, key="k3",
                  json={"levels": {"receivables": "none"}, "parts": {"publish": True},
                        "controls": {"certify": True}, "reason": "Collections moved to treasury"})
    assert replay.headers.get("Idempotent-Replayed") == "true"
    assert len(audit_rows("access.changed")) == 1


def test_an_administrator_cannot_take_the_admin_page_from_their_only_admin_role(anonymous):
    refused = call(anonymous, "rania", "PATCH", D + "/access/roles/cfo/grants",
                   json={"parts": {"admin": False}, "reason": "tidy up"})
    assert refused.status_code == 403


def test_effective_access_and_who_can_see_a_domain(anonymous):
    call(anonymous, "hana", "GET", D + "/access/me")
    call(anonymous, "layla", "GET", D + "/access/me")
    hana = call(anonymous, "rania", "GET", D + "/access/people/hana/effective").json()
    assert hana["roles"] == ["recv"] and hana["scope"] == "company"
    assert hana["grants"] == [{"business": "Development", "projects": None}]
    assert hana["levels"]["receivables"] == "export" and hana["parts"]["lensManage"]
    unknown = call(anonymous, "rania", "GET", D + "/access/people/nobody/effective")
    assert unknown.status_code == 404
    who = call(anonymous, "rania", "GET", D + "/access/domains/receivables/who").json()
    entries = {e["role"]: e for e in who["entries"]}
    assert entries["recv"] == {"role": "recv", "level": "export", "people": ["hana"]}
    assert entries["lead"]["level"] == "tracked" and entries["lead"]["people"] == ["layla"]
    assert "data_admin" not in entries
    assert call(anonymous, "rania", "GET", D + "/access/domains/nope/who").status_code == 404


def test_preview_as_a_role_shows_exactly_what_that_role_sees_and_refuses_writes(anonymous):
    hana_view = call(anonymous, "hana", "GET", "/api/v1/filters").json()
    preview = {"X-Data-Preview-As": "recv"}
    shown = call(anonymous, "rania", "GET", "/api/v1/filters", headers=preview).json()
    assert shown["businesses"] == hana_view["businesses"] == ["Development"]
    as_role = call(anonymous, "rania", "GET", D + "/access/me", headers=preview).json()
    assert as_role["previewing"] == "recv" and as_role["role"]["id"] == "recv"
    assert as_role["person"]["id"] == "rania"
    assert as_role["role"]["levels"] == call(anonymous, "hana", "GET",
                                             D + "/access/me").json()["role"]["levels"]
    cash = call(anonymous, "rania", "GET", D + "/figures", params={"kpi": "FREE_CASH"},
                headers=preview)
    assert cash.status_code == 403
    write = call(anonymous, "rania", "PATCH", D + "/access/roles/recv/grants", headers=preview,
                 json={"levels": {"cash": "view"}, "reason": "x"})
    assert write.status_code == 403
    # A previewed role without the admin part cannot open Admin.
    assert call(anonymous, "rania", "GET", D + "/access/roles", headers=preview).status_code == 403
    # Only an administrator may preview; an unknown role is not found.
    assert call(anonymous, "hana", "GET", D + "/access/me", headers=preview).status_code == 403
    assert call(anonymous, "rania", "GET", D + "/access/me",
                headers={"X-Data-Preview-As": "nobody"}).status_code == 404


def test_a_role_nobody_holds_previews_with_no_rows_unless_it_is_a_group_role(anonymous):
    hod = call(anonymous, "rania", "GET", D + "/access/me", headers={"X-Data-Preview-As": "hod"})
    assert hod.json()["scope"] == []
    ceo = call(anonymous, "rania", "GET", D + "/access/me", headers={"X-Data-Preview-As": "ceo"})
    assert ceo.json()["scope"] == "*"


def test_personas_list_every_role_with_the_apps_four_first(anonymous):
    call(anonymous, "karim", "GET", D + "/access/me")
    personas = call(anonymous, "yousef", "GET", D + "/access/personas").json()
    assert [p["id"] for p in personas][:4] == ["cfo", "ceo", "hod", "emp"]
    hod = personas[2]
    assert hod == {"id": "hod", "person": "karim", "name": "Karim Haddad",
                   "title": "Head of department", "role": "hod", "initials": "KH"}
    nobody = next(p for p in personas if p["id"] == "fc")
    assert nobody["person"] == "" and nobody["name"] == "Finance controller"


def test_a_role_is_added_from_a_preset_with_a_reason(anonymous):
    body = {"id": "treasury", "name": "Treasury", "preset": "fc", "reason": "New team"}
    created = call(anonymous, "rania", "POST", D + "/access/roles", json=body)
    assert created.status_code == 201, created.text
    assert created.json()["levels"]["close"] == "export" and created.json()["preset"] == "fc"
    again = call(anonymous, "rania", "POST", D + "/access/roles", key="other", json=body)
    assert again.status_code == 422
    nameless = call(anonymous, "rania", "POST", D + "/access/roles", key="k-nameless",
                    json=body | {"id": "x2", "reason": ""})
    assert nameless.json()["code"] == "needs_reason"
    assert audit_rows("role.created")[0]["reason"] == "New team"
    me = call(anonymous, "hana", "GET", D + "/access/me") and None
    assert me is None
    held = as_brain("hana", "GET", D + "/access/me",
                    pos=[{"role": "treasury", "at": "group", "ref": None}])
    assert anonymous.get(D + "/access/me", headers=held).json()["scope"] == "*"


def test_mappings_change_with_a_reason_and_unmapped_places_see_nothing(anonymous):
    listed = call(anonymous, "rania", "GET", D + "/access/mappings").json()["items"]
    assert {"kind": "company", "brainId": "co-development", "business": "Development",
            "projects": None} in [{k: v for k, v in m.items() if k not in ("id", "version")}
                                  for m in listed]
    path = D + "/access/mappings/company/co-development"
    missing = call(anonymous, "rania", "PUT", path, json={"items": []})
    assert missing.json()["code"] == "needs_reason"
    cleared = call(anonymous, "rania", "PUT", path, key="k-clear",
                   json={"items": [], "reason": "Company restructured"})
    assert cleared.status_code == 200 and cleared.json() == {"items": []}
    assert call(anonymous, "hana", "GET", "/api/v1/filters").json()["businesses"] == []
    remapped = call(anonymous, "rania", "PUT", path, key="k-remap",
                    json={"items": [{"business": "Development"}, {"business": "Trading"}],
                          "reason": "Trading joined"})
    assert [m["business"] for m in remapped.json()["items"]] == ["Development", "Trading"]
    assert call(anonymous, "hana", "GET", "/api/v1/filters").json()["businesses"] == [
        "Development", "Trading"]
    assert [e["reason"] for e in audit_rows("mapping.changed")] == ["Company restructured",
                                                                     "Trading joined"]


def test_the_mapping_seed_fits_devbrains_organisation():
    from app.modules.access.service import seed_mapping_rows

    org = devbrain()
    rows = {(r["kind"], r["brain_id"]): r for r in seed_mapping_rows()}
    for company in org["companies"]:
        assert rows[("company", company["id"])]["business"] == company["data_business"]
    business_of = {c["id"]: c["data_business"] for c in org["companies"]}
    for project in org["projects"]:
        row = rows[("project", project["id"])]
        assert row["projects"] == project["data_projects"]
        assert row["business"] == business_of[project["company_id"]]
    for department in org["departments"]:
        row = rows.get(("department", department["id"]))
        if row:
            assert row["business"] == business_of[department["company_id"]]
            delivered = sorted(c for p in org["projects"] if p["department_id"] == department["id"]
                               for c in p["data_projects"])
            assert row["projects"] is None or sorted(row["projects"]) == delivered


def test_a_stale_version_is_refused_with_the_current_role(anonymous):
    path = D + "/access/roles/recv/grants"
    first = call(anonymous, "rania", "PATCH", path, key="v1", headers={"If-Match": '"1"'},
                 json={"levels": {"vat": "view"}, "reason": "Covers VAT"})
    assert first.status_code == 200, first.text
    stale = call(anonymous, "nadia", "PATCH", path, key="v2", headers={"If-Match": '"1"'},
                 json={"levels": {"vat": "none"}, "reason": "Undo"})
    assert stale.status_code == 409 and stale.json()["code"] == "version_conflict"
    roles = call(anonymous, "nadia", "GET", D + "/access/roles").json()["items"]
    assert next(r for r in roles if r["id"] == "recv")["levels"]["vat"] == "view"


def test_a_preview_names_the_persons_own_role_so_the_way_back_is_known(anonymous):
    own = call(anonymous, "rania", "GET", D + "/access/me").json()
    assert own["ownRole"] == "cfo" and own["previewing"] is None
    shown = call(anonymous, "rania", "GET", D + "/access/me",
                 headers={"X-Data-Preview-As": "emp"}).json()
    assert shown["ownRole"] == "cfo" and shown["role"]["id"] == "emp"
