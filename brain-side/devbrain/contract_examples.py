"""The integration API's recorded examples: both sides of the contract test read them.

`python -m devbrain.contract_examples` runs a fixed sequence of calls against the integration router over devbrain's
services and writes `contract/integration-examples.json`. brain-side's test regenerates it and fails if the file
differs (the router or schemas changed without the examples); the engine's test (`engine/tests/brain`) replays each
example through `app.brain.BrainClient` and checks the request it sends and the result it reads.

Volatile values (task ids, timestamps) are replaced with fixed ones so the file is stable.
"""

import asyncio
import json
import re
import sys
from pathlib import Path

from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from integration_api import build_integration_router

from .seed import load_seed
from .services import DevBrainServices
from .store import Store

EXAMPLES_FILE = Path(__file__).resolve().parent.parent / "contract" / "integration-examples.json"
TOKEN = "example-service-token"
BASE = "/internal/data/v1"
TASK = {"link_id": "lnk-1", "project_id": "prj-trt", "owner_id": "layla", "due_date": "2027-01-15",
        "title": "Bring Tréppan Tower collections back to plan", "work_area_id": None, "parent_task_id": None,
        "description": None, "watchers": ["hana"], "add_owner_to_project": True}
EVENT = {"id": "evt_1", "type": "signal.escalated", "at": "2026-12-15T06:10:00Z", "to": ["rania"],
         "object": {"type": "signal", "id": "sig-1"}, "text": "Tréppan Tower collections below plan, third load",
         "link": "/data/lens/sig-1", "channels": ["app"], "bundle": True}
_STAMP = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(\.\d+)?(\+00:00|Z)")


def _steps(task_id: str) -> list[tuple[str, str, str, dict, dict | None, dict | None]]:
    """(name, method, path, query, headers, json)."""
    acting = lambda p, **k: {"X-Acting-Person": p, **k}  # noqa: E731
    return [
        ("meta", "GET", "/meta", {}, None, None),
        ("people", "GET", "/people", {"ids": "rania,layla"}, None, None),
        ("search_people", "GET", "/people/search", {"q": "lay", "limit": "20"}, None, None),
        ("positions", "GET", "/people/karim/positions", {}, None, None),
        ("positions_unknown", "GET", "/people/nobody/positions", {}, None, None),
        ("org", "GET", "/org", {}, None, None),
        ("project_members", "GET", "/projects/prj-trt/members", {}, acting("layla"), None),
        ("create_task", "POST", "/tasks", {}, acting("hana", **{"Idempotency-Key": "lnk-1"}), TASK),
        ("create_task_replay", "POST", "/tasks", {}, acting("hana", **{"Idempotency-Key": "lnk-1"}), TASK),
        ("create_task_mismatch", "POST", "/tasks", {}, acting("hana", **{"Idempotency-Key": "lnk-1"}),
         {**TASK, "title": "Another task"}),
        ("create_task_forbidden", "POST", "/tasks", {}, acting("yousef", **{"Idempotency-Key": "lnk-2"}),
         {**TASK, "link_id": "lnk-2", "project_id": "prj-lkc"}),
        ("tasks", "GET", "/tasks", {"link_ids": "lnk-1", "limit": "200"}, None, None),
        ("add_fact", "POST", f"/tasks/{task_id}/facts", {}, {"Idempotency-Key": "fact-1"},
         {"fact_id": "fact-1", "kind": "target_met", "load_id": "load-2", "at": "2026-12-16T06:10:00+00:00"}),
        ("add_watcher", "POST", f"/tasks/{task_id}/watchers", {},
         acting("karim", **{"Idempotency-Key": f"watch:{task_id}:karim"}), {"person_id": "karim"}),
        ("notify", "POST", "/notifications", {}, {"Idempotency-Key": "evt_1"}, EVENT),
        ("context_search", "POST", "/context/search", {}, acting("layla"),
         {"project_ids": [], "terms": ["collections"], "kinds": ["meeting", "mail", "task"], "limit": 20}),
        ("meeting_series", "GET", "/meetings/series", {"project_id": "prj-trt"}, acting("layla"), None),
        ("meeting_statements", "GET", "/meetings/mtg-trt-1/statements", {}, acting("layla"), None),
        ("meeting_statements_forbidden", "GET", "/meetings/mtg-close-1/statements", {}, acting("layla"), None),
        ("unauthenticated", "GET", "/org", {}, {"Authorization": "Bearer wrong"}, None),
    ]


async def record() -> dict:
    services = DevBrainServices(load_seed(), Store(":memory:"))
    app = FastAPI()
    app.include_router(build_integration_router(services=services, service_token=TOKEN))
    out: list[dict] = []
    task_id = "tsk-pending"
    async with AsyncClient(transport=ASGITransport(app), base_url="http://brain") as client:
        for name, method, path, query, headers, body in _steps("{task_id}"):
            real_path = path.replace("{task_id}", task_id)
            sent = {"Authorization": f"Bearer {TOKEN}", **(headers or {})}
            if "{task_id}" in json.dumps(headers or {}):
                sent = json.loads(json.dumps(sent).replace("{task_id}", task_id))
            r = await client.request(method, BASE + real_path, params=query, headers=sent, json=body)
            answer = r.json()
            if name == "create_task":
                task_id = answer["id"]
            out.append({"name": name,
                        "request": {"method": method, "path": path, "query": query,
                                    "headers": dict(headers or {}),
                                    "json": body},
                        "response": {"status": r.status_code, "json": answer}})
    text = json.dumps(out, ensure_ascii=False).replace(task_id, "{task_id}")
    text = _STAMP.sub("2026-12-15T06:10:00Z", text)
    return {"contract": "1", "base": BASE, "service_token": TOKEN, "examples": json.loads(text)}


def render(examples: dict) -> str:
    return json.dumps(examples, ensure_ascii=False, indent=2) + "\n"


def main() -> int:
    EXAMPLES_FILE.parent.mkdir(parents=True, exist_ok=True)
    EXAMPLES_FILE.write_text(render(asyncio.run(record())), encoding="utf-8")
    print(f"wrote {EXAMPLES_FILE}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
