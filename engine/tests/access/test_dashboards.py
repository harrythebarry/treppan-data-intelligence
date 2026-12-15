"""Who may list dashboards, for every seeded role. finance-port found both routes answering 403
for everyone: the engine was running without this module's builder, so nobody held `boards`."""

import pytest

from app.modules.access.service import seed
from tests.access.conftest import as_brain

ROUTES = ("/api/v1/dashboards", "/api/v1/dashboards/library")
PLACE = {"group": {"at": "group", "ref": None},
         "company": {"at": "company", "ref": "co-development"},
         "department": {"at": "department", "ref": "dep-dev-delivery"},
         "projects": {"at": "project", "ref": "prj-trt"}}
PRESETS = {p["id"]: p for p in seed()["presets"]}


@pytest.mark.parametrize("role", PRESETS)
@pytest.mark.parametrize("path", ROUTES)
def test_a_seeded_role_lists_dashboards_exactly_when_it_holds_databoards(anonymous, role, path):
    preset = PRESETS[role]
    held = [{"role": role, **PLACE[preset["reach"]]}]
    # No Brain permission: the role alone decides.
    answer = anonymous.get(path, headers=as_brain("yousef", "GET", path, pos=held, perms=[]))
    if "boards" in preset["parts"]:
        assert answer.status_code == 200, answer.text
    else:
        assert answer.status_code == 403


def test_the_seed_has_roles_on_both_sides_of_that_rule():
    with_boards = {r for r, p in PRESETS.items() if "boards" in p["parts"]}
    assert with_boards == {"cfo", "ceo", "fc", "recv", "hod", "lead", "emp"}
    assert set(PRESETS) - with_boards == {"data_admin"}


@pytest.mark.parametrize("path", ROUTES)
def test_a_person_with_no_role_is_refused_dashboards(anonymous, path):
    answer = anonymous.get(path, headers=as_brain("yousef", "GET", path, pos=[], perms=[]))
    assert answer.status_code == 403
