from __future__ import annotations

import asyncio

from devbrain.contract_examples import EXAMPLES_FILE, record, render
from integration_api import schemas

SCHEMA_FOR = {
    "meta": schemas.MetaOut, "people": schemas.PeopleOut, "search_people": schemas.PeopleOut,
    "positions": schemas.PositionsOut, "org": schemas.OrgOut, "project_members": schemas.MembersOut,
    "create_task": schemas.TaskOut, "create_task_replay": schemas.TaskOut, "tasks": schemas.TaskPageOut,
    "add_fact": schemas.FactOut, "add_watcher": schemas.TaskOut, "notify": schemas.NotificationOut,
    "context_search": schemas.ContextSearchOut, "meeting_series": schemas.SeriesListOut,
    "meeting_statements": schemas.MeetingStatementsOut,
}


def test_the_committed_examples_are_what_the_router_answers_today():
    """If this fails, the integration API changed: run `python -m devbrain.contract_examples`, then make the engine's
    client (`engine/app/brain`) and docs/contracts/brain-integration.md agree, and run engine/tests/brain."""
    assert EXAMPLES_FILE.read_text(encoding="utf-8") == render(asyncio.run(record()))


def test_every_success_example_fits_its_schema_and_every_error_has_a_code():
    import json

    data = json.loads(EXAMPLES_FILE.read_text(encoding="utf-8"))
    names = set()
    for example in data["examples"]:
        names.add(example["name"])
        status, body = example["response"]["status"], example["response"]["json"]
        if status < 400:
            SCHEMA_FOR[example["name"]].model_validate(body)
        else:
            assert set(body["detail"]) == {"code", "message"}
    assert set(SCHEMA_FOR) <= names


def test_every_route_of_the_router_has_an_example():
    import json

    from fastapi import FastAPI

    from integration_api import build_integration_router

    app = FastAPI()
    app.include_router(build_integration_router(services=None, service_token="x"))  # type: ignore[arg-type]
    routes = {(m, r.path.removeprefix("/internal/data/v1")) for r in app.routes if hasattr(r, "methods")
              for m in r.methods if r.path.startswith("/internal/data/v1")}
    data = json.loads(EXAMPLES_FILE.read_text(encoding="utf-8"))
    covered = set()
    for e in data["examples"]:
        path = e["request"]["path"]
        for method, template in routes:
            parts, tparts = path.split("/"), template.split("/")
            if method == e["request"]["method"] and len(parts) == len(tparts) and all(
                    t.startswith("{") or t == p for p, t in zip(parts, tparts)):
                covered.add((method, template))
    assert routes - covered == set()
