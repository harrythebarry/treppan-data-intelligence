"""One company's person, with every domain open at that company: each figure route answers with that company's rows.

Their "Group" is the company, so each figure has to equal what the CFO reads for the company by name, and no answer may
name a place of another company."""

import re

import pytest

from app.main import app
from app.platform.routes import route_list
from tests.access.conftest import as_brain
from tests.access.test_every_route import ROUTES, call_for
from tests.access_matrix.calls import changes
from tests.access_matrix.test_matrix import objects  # noqa: F401

D = "/api/data/v1"
COMPANY = "Development"
POS = [{"role": "fc", "at": "company", "ref": "co-development"}]
# The built-in templates are the same list for everybody: a template for a company names it, and holds no figure.
NAMES_FOR_ALL = {("GET", D + "/templates"), ("GET", "/api/v1/dashboards/library")}


def theirs(client, method, path, **sent):
    headers = as_brain("omar", method, path, pos=POS)
    if method != "GET":
        from uuid import uuid4

        headers["Idempotency-Key"] = uuid4().hex
    return client.request(method, path, headers=headers, **sent)


def cfo(client, path, **params):
    return client.get(path, params=params, headers=as_brain("rania", "GET", path))


@pytest.fixture
def places(loads):
    """(the other companies' entities; the names of their entities, customers and suppliers; the person's own names).

    A customer or supplier both sides deal with is left out, and so is a company's own name: the catalogue uses words
    such as "Trading" of itself."""
    from sqlalchemy import text

    from app.db import analytics_connection
    from app.modules.figures.service import active_load, organisation

    pub = active_load()
    held = organisation(pub)["entities"]
    inside, outside = set(), set()
    with analytics_connection(pub, scope="*") as conn:
        for sql in ("SELECT DISTINCT business, customer AS name FROM analytics.v_receivables",
                    "SELECT DISTINCT business, vendor AS name FROM analytics.v_payables",
                    "SELECT business, entity_name AS name FROM analytics.v_entities"):
            for business, name in conn.execute(text(sql)):
                (inside if business == COMPANY else outside).add(name)
    entities = {e["entity_name"] for e in held if e["business"] != COMPANY}
    outside = {n for n in outside - inside if n and len(n) > 5}
    assert len(entities) > 3 and len(outside) > 20
    return entities, outside, {n for n in inside if n and len(n) > 5}


def test_every_figure_of_the_group_is_their_companys_figure(anonymous, places):
    kpis = [k["id"] for k in cfo(anonymous, D + "/kpis", limit=200).json()["items"]]
    same, other = [], []
    for kpi in kpis:
        mine = theirs(anonymous, "GET", D + "/figures", params={"kpi": kpi, "slice": "Group"})
        company = cfo(anonymous, D + "/figures", kpi=kpi, slice=COMPANY)
        if mine.status_code != 200 or company.status_code != 200:
            assert mine.status_code == company.status_code, (kpi, mine.text[:200], company.text[:200])
            continue
        assert mine.json()["value"] == company.json()["value"], kpi
        same.append(kpi)
        if cfo(anonymous, D + "/figures", kpi=kpi, slice="Group").json()["value"] != mine.json()["value"]:
            other.append(kpi)
    assert len(same) > 30 and len(other) > 20, (len(kpis), len(same), len(other))


def test_another_companys_figure_and_its_projects_are_refused(anonymous, places):
    entities, _, _ = places
    businesses = {b for b in cfo(anonymous, D + "/dimensions").json()["companies"]} - {COMPANY}
    assert businesses
    for place in [*sorted(businesses), *sorted(entities)]:
        assert cfo(anonymous, D + "/figures", kpi="AR_OPEN", slice=place).status_code == 200, place
        for path in ("/figures", "/figures/transactions", "/evidence/context", "/tracked-tasks/suggest"):
            answer = theirs(anonymous, "GET", D + path, params={"kpi": "AR_OPEN", "slice": place})
            assert answer.status_code == 403, (path, place, answer.text[:200])


def test_no_read_names_a_place_of_another_company(anonymous, objects, places):  # noqa: F811
    _, outside, inside = places
    word = re.compile(r"(?<![\w-])(" + "|".join(re.escape(p) for p in sorted(outside, key=len, reverse=True)) + r")(?![\w-])")
    own = re.compile("|".join(re.escape(p) for p in inside))
    said, cfos, mine, export = {}, set(), set(), ("POST", "/api/v1/drill/export")
    for route in route_list(app):
        key = route["method"], route["path"]
        if route["access"] in ("internal", "public") or changes(*key) or not isinstance(ROUTES.get(key), dict):
            continue
        method, path, sent = call_for(key, objects)
        answer = theirs(anonymous, method, path, **sent)
        assert answer.status_code < 500, (path, answer.text[:200])
        if found := set(word.findall(answer.text)):
            said[key] = sorted(found)[:4]
        mine |= {key} if answer.status_code == 200 and own.search(answer.text) else set()
        headers = as_brain("rania", method, path) | ({"Idempotency-Key": f"cfo{path}"} if method != "GET" else {})
        cfos |= {key} if word.search(anonymous.request(method, path, headers=headers, **sent).text) else set()
    assert {k: v for k, v in said.items() if k not in NAMES_FOR_ALL} == {}
    # The routes that would have shown it: where the CFO is told of other companies, this person is told of their own.
    telling = cfos - NAMES_FOR_ALL
    assert len(telling) > 5 and telling - mine == {export}, sorted(telling - mine)
    # The finance manager has no export. hana does, at the same company: her file holds its rows and nobody else's.
    method, path, sent = call_for(export, objects)
    headers = as_brain("hana", method, path) | {"Idempotency-Key": "hana-export"}
    file = anonymous.request(method, path, headers=headers, **sent)
    assert file.status_code == 200 and own.search(file.text) and not word.search(file.text), file.text[:300]
