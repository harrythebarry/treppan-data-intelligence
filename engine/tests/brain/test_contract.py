"""The integration API's recorded examples, replayed through the engine's client.

The examples are written by brain-side from the real router over devbrain (`python -m devbrain.contract_examples`)
and checked there against the router; here each one checks the request the client sends (method, path, query,
headers, body) and that the client reads the answer. Together the two tests hold both halves to one contract.
"""

from __future__ import annotations

import json
from datetime import UTC, date, datetime
from pathlib import Path

import httpx
import pytest

from app.brain import (
    BrainClient,
    BrainConflict,
    BrainError,
    BrainForbidden,
    BrainSettings,
    BrainUnavailable,
    ContextQuery,
    Fact,
    TaskRequest,
)

EXAMPLES = Path(__file__).resolve().parents[3] / "brain-side" / "contract" / "integration-examples.json"
TASK_ID = "tsk-replayed"

pytestmark = pytest.mark.skipif(not EXAMPLES.exists(), reason="brain-side's contract examples are not in this tree")


def _load() -> dict:
    return json.loads(EXAMPLES.read_text(encoding="utf-8").replace("{task_id}", TASK_ID))


def _normal(value):
    """Times written either way (Z or +00:00) compare equal."""
    return json.loads(json.dumps(value).replace("+00:00", "Z"))


class Replay(httpx.BaseTransport):
    def __init__(self, example: dict, base_path: str) -> None:
        self.example, self.base_path, self.seen = example, base_path, 0

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        self.seen += 1
        want = self.example["request"]
        assert request.method == want["method"]
        assert request.url.path == self.base_path + want["path"]
        assert dict(request.url.params) == want["query"]
        for header, value in want["headers"].items():
            assert request.headers.get(header) == value, header
        if want["json"] is None:
            assert request.content == b""
        else:
            assert _normal(json.loads(request.content)) == _normal(want["json"])
        response = self.example["response"]
        return httpx.Response(response["status"], json=response["json"])


def client_for(example: dict, data: dict) -> tuple[BrainClient, Replay]:
    token = data["service_token"]
    if "Authorization" in example["request"]["headers"]:
        token = example["request"]["headers"]["Authorization"].removeprefix("Bearer ")
    else:
        example["request"]["headers"]["Authorization"] = f"Bearer {token}"
    replay = Replay(example, data["base"])
    settings = BrainSettings(_env_file=None, integration_url="http://brain" + data["base"], service_token=token,
                             retries=0)
    return BrainClient(settings, transport=replay), replay


TASK = TaskRequest(link_id="lnk-1", project_id="prj-trt", owner_id="layla", due_date=date(2027, 1, 15),
                   title="Bring Tréppan Tower collections back to plan", watchers=("hana",))
EVENT = {"id": "evt_1", "type": "signal.escalated", "at": "2026-12-15T06:10:00Z", "to": ["rania"],
         "object": {"type": "signal", "id": "sig-1"}, "text": "Tréppan Tower collections below plan, third load",
         "link": "/data/lens/sig-1", "channels": ["app"], "bundle": True}


def _call(name: str, c: BrainClient):
    calls = {
        "meta": lambda: c.meta(),
        "people": lambda: c.people(["rania", "layla"]),
        "search_people": lambda: c.search_people("lay", 20),
        "positions": lambda: c.positions("karim"),
        "positions_unknown": lambda: c.positions("nobody"),
        "org": lambda: c.org(),
        "project_members": lambda: c.project_members("layla", "prj-trt"),
        "create_task": lambda: c.create_task("hana", TASK, "lnk-1"),
        "create_task_replay": lambda: c.create_task("hana", TASK, "lnk-1"),
        "create_task_mismatch": lambda: c.create_task("hana", TaskRequest(**{**TASK.__dict__, "title": "Another task"}),
                                                      "lnk-1"),
        "create_task_forbidden": lambda: c.create_task(
            "yousef", TaskRequest(**{**TASK.__dict__, "link_id": "lnk-2", "project_id": "prj-lkc"}), "lnk-2"),
        "tasks": lambda: c.tasks(link_ids=["lnk-1"]),
        "add_fact": lambda: c.add_fact(TASK_ID, Fact("fact-1", "target_met", "load-2",
                                                      datetime(2026, 12, 15, 6, 10, tzinfo=UTC))),
        "add_watcher": lambda: c.add_watcher("karim", TASK_ID, "karim"),
        "notify": lambda: c.notify(EVENT),
        "context_search": lambda: c.context_search("layla", ContextQuery(terms=("collections",),
                                                                         kinds=("meeting", "mail", "task"))),
        "meeting_series": lambda: c.meeting_series("layla", "prj-trt"),
        "meeting_statements": lambda: c.meeting_statements("layla", "mtg-trt-1"),
        "meeting_statements_forbidden": lambda: c.meeting_statements("layla", "mtg-close-1"),
        "unauthenticated": lambda: c.org(),
    }
    return calls[name]()


def test_every_example_has_a_client_call():
    names = {e["name"] for e in _load()["examples"]}
    assert len(names) >= 20
    client = BrainClient(BrainSettings(_env_file=None, integration_url="", service_token=""))
    for name in names:
        try:
            _call(name, client)
        except KeyError:
            pytest.fail(f"no client call for the example {name}")
        except BrainUnavailable:
            pass  # not configured, so nothing was sent: expected


@pytest.mark.parametrize("name", [e["name"] for e in (_load()["examples"] if EXAMPLES.exists() else [])])
def test_the_client_sends_and_reads_each_example(name):
    data = _load()
    example = next(e for e in data["examples"] if e["name"] == name)
    client, replay = client_for(example, data)
    status = example["response"]["status"]
    if status >= 400 and name != "positions_unknown":
        expected = {403: BrainForbidden, 409: BrainConflict}.get(status, BrainError)
        with pytest.raises(expected) as raised:
            _call(name, client)
        assert raised.value.status == status
        assert raised.value.code == example["response"]["json"]["detail"]["code"]
    else:
        result = _call(name, client)
        _check(name, result)
    assert replay.seen == 1


def _check(name: str, result) -> None:
    if name == "meta":
        assert result.contract == "1"
    elif name == "people":
        assert [p.id for p in result] == ["rania", "layla"]
    elif name == "positions":
        assert result.person_id == "karim" and result.positions[0].as_claim() == {
            "role": "hod", "at": "department", "ref": "dep-dev-delivery"}
        assert "data.finance:read" in result.perms
    elif name == "positions_unknown":
        assert result is None
    elif name == "org":
        assert any(p.work_areas for p in result.projects) and result.companies
    elif name in ("create_task", "create_task_replay", "add_watcher"):
        assert result.id == TASK_ID and result.link_id == "lnk-1" and result.status == "open"
        assert result.due_date == date(2027, 1, 15) and result.raiser_id == "hana"
    elif name == "tasks":
        assert [t.id for t in result] == [TASK_ID]
    elif name == "add_fact":
        assert result.applied and result.data_state == "figure_moved"
    elif name == "notify":
        assert result.accepted and not result.duplicate
    elif name == "context_search":
        assert result.items and result.hidden_count >= 0
    elif name == "meeting_statements":
        assert result.series_id == "ser-trt-weekly" and result.statements
