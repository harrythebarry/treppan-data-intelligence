"""The running product (loads, a Brain in memory, devbrain's people), and what each person is shown of it.

Every "nothing is found" here is asked beside somebody for whom the thing is found: a planted value is first looked for
where it belongs, then where it does not."""

import re

import pytest

from app.db import all_rows
from tests.access.conftest import access_hooks  # noqa: F401
from tests.evidence.conftest import ev  # noqa: F401
from tests.lens.conftest import days, desk  # noqa: F401
from tests.rooms.conftest import rooms  # noqa: F401
from tests.test_lenses import tuned  # noqa: F401

PLANTED = "87654321"                    # a figure nobody could meet by chance


def spoken(value: str) -> str:
    """A text with the marks people put between digits taken out, so 87,654,321 is found as 87654321."""
    return re.sub(r"(?<=\d)[,   ](?=\d)", "", value)


def audit_text(desk, who="nadia", pages=40):  # noqa: F811
    """Every audit row as this person is answered, as one raw text. nadia's own levels are all none."""
    out, cursor = [], None
    for _ in range(pages):
        answer = desk.ask(who, "GET", "/audit", params={"limit": 200, **({"cursor": cursor} if cursor else {})},
                          expect=200)
        out.append(answer.text)
        cursor = answer.json()["next"]
        if not cursor:
            break
    return spoken("\n".join(out))


def rows_text(sql, params=None):
    return spoken("\n".join(str(dict(r)) for r in all_rows(sql, params or {})))


@pytest.fixture
def grants(access_hooks):  # noqa: F811
    """Change what a role opens, as its administrator does."""
    from app.db import engine
    from app.platform.people import actor_for_person

    def change(role, **patch):
        with engine().begin() as conn:
            access_hooks.update_grants(conn, actor_for_person("rania"), role, patch, "A test")
    return change
