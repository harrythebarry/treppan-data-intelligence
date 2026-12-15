from datetime import UTC, date, datetime, timedelta

import pytest

from app.brain.schemas import ContextItem, Task
from tests.access.conftest import access_hooks  # noqa: F401
from tests.lens.conftest import COLLECTIONS, TOWER, days, desk  # noqa: F401
from tests.test_lenses import tuned  # noqa: F401

NOW = datetime.now(UTC)
LATER = (date.today() + timedelta(days=30)).isoformat()
RAISE = {"title": "Raise collections at Treppan Tower", "kpi": COLLECTIONS, "slice": TOWER, "where": "", "owner": "layla",
         "target": 90, "due": LATER, "evidence": {"what": "Collections reach the plan", "where": [], "draftedFrom": "figure"}}


class Evidence:
    """The desk with what Evidence's tests keep doing."""

    def __init__(self, desk):  # noqa: F811
        self.desk, self.brain = desk, desk.brain

    def __getattr__(self, name):
        return getattr(self.desk, name)

    def tick(self):
        assert self.desk.clock("tasks.brain") == "ran"
        assert self.desk.clock("evidence.cases") == "ran"

    def raised(self, who="hana", **more):
        return self.desk.post(who, "/tracked-tasks", {**RAISE, **more}, expect=201)

    def plain_task(self, id_="tsk-plain", title="Send the collections report", owner="layla", raiser="hana", **more):
        """A task Data did not raise: somebody wrote it on the board, or a meeting did."""
        self.brain.tasks_by_id[id_] = Task(id=id_, project_id="prj-trt", title=title, status="open", url=f"/projects/prj-trt/{id_}",
                                           owner_id=owner, raiser_id=raiser, created_at=NOW - timedelta(days=2), **more)
        return id_

    def describe(self, task, who="hana", expect=200, version=None, **more):
        body = {"what": "The collections report reached the bank", "where": [{"kind": "mail", "label": "Sent mail"},
                                                                          {"kind": "documents", "label": "Project documents"}],
                "draftedFrom": "manual", **more}
        return self.desk.ask(who, "PUT", f"/tasks/{task}/evidence-description", body, expect=expect, version=version).json()

    def done(self, task):
        self.brain.mark(task, "done")
        self.tick()

    def case_of(self, who, task, queue="all"):
        return next(c for c in self.desk.get(who, "/cases", queue=queue) if c.get("task") == task)

    def get_all(self, who, params):
        return self.desk.ask(who, "GET", "/evidence/context", params=params, expect=200).json()


def record(kind, id_, title, readers=None, project="prj-trt"):
    return (ContextItem(kind=kind, id=id_, title=title, link=f"/projects/{project}/{kind}/{id_}", at=NOW, project_id=project),
            readers)


@pytest.fixture
def ev(desk):  # noqa: F811
    desk.activate(1)
    return Evidence(desk)
