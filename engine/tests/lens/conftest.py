"""Data Lens and the tasks module on the three loads, with a stub Brain and devbrain's people signed in by token.

Each load is followed on its own working day unless a test says otherwise, so news is never held back by accident."""

from datetime import date, timedelta
from uuid import uuid4

import pytest

from app.brain import use_brain
from app.brain.schemas import Company, Department, Org, Project, WorkArea
from app.brain.stub import DEFAULT_PEOPLE, StubBrain
from app.db import all_rows
from tests.access.conftest import access_hooks, as_brain  # noqa: F401
from tests.conftest import SOURCES
from tests.test_lenses import drain, tuned  # noqa: F401

D = "/api/data/v1"
COLLECTIONS = "COLLECTIONS_VS_PLAN"
TOWER = "Treppan Tower"

ORG = Org(
    companies=(Company("co-development", "Fakhruddin Properties Development"),),
    departments=(Department("dep-dev-delivery", "Development & Delivery", "co-development"),),
    projects=(
        Project("prj-trt", "Tréppan Tower", "co-development", "dep-dev-delivery", "layla",
                work_areas=(WorkArea("wa-sales", "Sales and collections"),)),
        Project("prj-finops-development", "Finance operations", "co-development", None, "rania",
                work_areas=tuple(WorkArea(f"fin-{a.lower()}", a) for a in (
                    "Receivables", "Treasury", "Tax", "Payables", "Close"))),
    ))


class Desk:
    """The running product, as a test uses it: people, loads and the worker."""

    def __init__(self, client, anonymous, loads, brain, days):
        self.client, self.anonymous, self.loads, self.brain, self.days = client, anonymous, loads, brain, days

    def ask(self, who, method, path, json=None, version=None, key=None, params=None, expect=None):
        headers = as_brain(who, method, D + path)
        if method != "GET":
            headers["Idempotency-Key"] = key or uuid4().hex
        if version is not None:
            headers["If-Match"] = str(version)
        answer = self.anonymous.request(method, D + path, json=json, headers=headers, params=params)
        if expect is not None:
            assert answer.status_code == expect, (answer.status_code, answer.text)
        return answer

    def get(self, who, path, **params):
        body = self.ask(who, "GET", path, params=params or None, expect=200).json()
        return body["items"] if isinstance(body, dict) and "items" in body else body

    def post(self, who, path, json=None, expect=200, **more):
        return self.ask(who, "POST", path, json=json, expect=expect, **more).json()

    def activate(self, number, day=None):
        """Load `number` (1..3) goes live, its lens runs end, and the worker's clock follows it."""
        from app.modules.lens import follow

        self.days["today"] = day or date(2026, 12, 1) + timedelta(days=number)
        pub = self.loads[number - 1]
        assert self.client.post(f"/api/v1/loads/{pub['id']}/activate", headers=SOURCES).status_code == 200
        drain()
        assert self.clock() == "ran"
        drain()
        assert follow.due() is None
        return pub

    def clock(self, name="lens.follow"):
        """One tick of the worker's clock, whenever the last one was."""
        from app.platform import schedule

        schedule._last.pop(name, None)
        return schedule.run_due()[name]

    def keep_up(self):
        from app.modules.tasks import verify

        return verify.keep_up()

    def signal(self, who, slice_=TOWER, lens="collections_watch", month="October"):
        return next(s for s in self.get(who, "/signals", lens=lens)
                    if s["slice"] == slice_ and (month is None or s["headline"].endswith(month)))


@pytest.fixture
def days(monkeypatch):
    from app.modules.lens import attention

    held = {"today": date(2026, 12, 1)}
    monkeypatch.setattr(attention, "today", lambda: held["today"])
    return held


@pytest.fixture
def desk(client, anonymous, loads, tuned, days):  # noqa: F811
    from app.brain import brain as port
    from app.platform.people import set_people_source

    # As app.brain.wiring does when Brain is configured: a job asks Brain who a person is now.
    set_people_source(lambda person: port().positions(person))
    try:
        with use_brain(StubBrain(people=DEFAULT_PEOPLE, org=ORG)) as stub:
            yield Desk(client, anonymous, loads, stub, days)
    finally:
        set_people_source(None)


def outbox(type_=None):
    return [dict(r) for r in all_rows("""SELECT * FROM di.outbox WHERE (CAST(:t AS text) IS NULL OR type LIKE :t)
                                         ORDER BY at, id""", {"t": type_})]
