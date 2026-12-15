"""A preview shows what a role opens, not what its viewer's own tasks open."""

from tests.access.conftest import access_hooks  # noqa: F401
from tests.lens.conftest import TOWER, days, desk  # noqa: F401
from tests.tasks.test_tracked_tasks import raise_task
from tests.test_lenses import tuned  # noqa: F401


def test_a_previewed_role_does_not_keep_the_viewers_own_tracked_figures(desk):  # noqa: F811
    from tests.access.conftest import as_brain

    made = raise_task(desk, "rania", kpi="AR_OPEN", target=1, direction="max")
    path = "/api/data/v1/figures"
    asked = {"kpi": "AR_OPEN", "slice": TOWER}
    assert desk.ask("rania", "GET", "/figures", params=asked).status_code == 200
    assert desk.ask("karim", "GET", "/figures", params=asked).status_code == 403
    preview = as_brain("rania", "GET", path) | {"X-Data-Preview-As": "hod"}
    assert desk.anonymous.get(path, params=asked, headers=preview).status_code == 403
    here = f"/api/data/v1/tracked-tasks/{made['id']}"
    shown = desk.anonymous.get(here, headers=as_brain("rania", "GET", here) | {"X-Data-Preview-As": "hod"})
    assert "now" not in shown.json() and "target" not in shown.json()


def test_a_preview_never_opens_more_than_its_viewer_and_says_what_it_leaves_out(desk):  # noqa: F811
    from tests.access.conftest import as_brain

    def me(who, role):
        path = "/api/data/v1/access/me"
        return desk.anonymous.get(path, headers=as_brain(who, "GET", path) | {"X-Data-Preview-As": role}).json()

    cut = me("nadia", "cfo")                     # she runs access, and opens no figure herself
    assert set(cut["role"]["levels"].values()) == {"none"} and cut["previewCut"] is True
    assert not cut["role"]["parts"].get("evidence") and cut["role"]["id"] == "cfo"
    whole = me("rania", "recv")                  # she may open all that receivables opens
    assert whole["previewCut"] is False and whole["role"]["levels"]["receivables"] == "export"


def test_a_preview_holds_nothing_of_the_viewers_own(desk):  # noqa: F811
    """Her boards, rooms, alerts and tasks are hers, not the role's. Every list still answers."""
    from tests.access.conftest import as_brain

    widget = next(w["id"] for w in desk.get("rania", "/widgets") if w["kpi"] == "AR_OPEN" and w["type"] == "kpi")
    desk.post("rania", "/boards", {"title": "Zephyr board", "widgets": [widget]}, expect=201)
    desk.post("rania", "/rooms", {"title": "Zephyr room", "kpi": "AR_OPEN", "slice": TOWER, "subject": {"kind": "blank"}}, expect=201)
    raise_task(desk, "rania", kpi="AR_OPEN", target=1, direction="max", title="Zephyr task")

    def read(path, **more):
        full = "/api/data/v1" + path
        return desk.anonymous.get(full, headers=as_brain("rania", "GET", full) | more)

    for path, own in (("/boards", True), ("/rooms", True), ("/tracked-tasks", True), ("/home/summary", False),
                      ("/home/daily", False), ("/home/needs-you", False), ("/home/followed", False), ("/me/alerts", False),
                      ("/ask/suggestions", False), ("/evidence/tracked", False), ("/signals", False), ("/cases", False)):
        assert not own or "Zephyr" in read(path).text, path
        shown = read(path, **{"X-Data-Preview-As": "ceo"})
        assert shown.status_code in (200, 403), (path, shown.text)
        assert "Zephyr board" not in shown.text and "Zephyr room" not in shown.text, path
    assert read("/access/me", **{"X-Data-Preview-As": "ceo"}).json()["person"]["id"] == "rania"
