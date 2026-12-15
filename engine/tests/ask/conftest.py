"""devbrain's people asking, and the figures screens they are compared with."""

from uuid import uuid4

import pytest

from tests.access.conftest import access_hooks, as_brain  # noqa: F401
from tests.boards.conftest import Person, stub_brain  # noqa: F401


class Asker(Person):
    def ask(self, question, context=None, **kwargs):
        body = {"question": question, **({"context": context} if context else {})}
        return self.call("POST", "/ask", json=body, **kwargs)

    def card(self, question, context=None, **kwargs):
        answer = self.ask(question, context, **kwargs)
        assert answer.status_code == 200, (answer.status_code, answer.text)
        return answer.json()

    def tool(self, name, **arguments):
        """A tool's answer over the MCP: (content, whether it was refused)."""
        reply = self.rpc("tools/call", {"name": name, "arguments": arguments})
        return reply["result"]["structuredContent"], reply["result"]["isError"]

    def rpc(self, method, params=None):
        answer = self.call("POST", "/mcp", json={"jsonrpc": "2.0", "id": uuid4().hex, "method": method,
                                                 "params": params or {}})
        assert answer.status_code == 200, (answer.status_code, answer.text)
        return answer.json()


@pytest.fixture
def person(anonymous, loads, stub_brain):  # noqa: F811
    from app.modules.boards import tiles

    tiles.forget_library()
    return lambda who, **claims: Asker(anonymous, who, **claims)


@pytest.fixture
def no_model(monkeypatch):
    """Any model call fails the test, whichever way it is made."""
    import app.ai as ai

    def never(*_args, **_kwargs):
        raise AssertionError("a model was called")

    for name in ("structured", "stream_narrative", "embed", "require_chat", "count_call"):
        monkeypatch.setattr(ai.AzureModels, name, never)
    for name in ("chat_client", "claude_client", "embedding_client"):
        monkeypatch.setattr(ai, name, never)


@pytest.fixture
def with_model(monkeypatch, client):
    """A model is set up, and it is the test double. `work()` runs the queued jobs as the worker would."""
    from app.jobs import claim
    from app.modules.ask import egress
    from app.worker import handle
    from tests.fakes import FakeModels

    monkeypatch.setattr(egress, "model_ready", lambda: True)
    def work(model=None):
        ran = []
        while job := claim():
            handle(job, model or FakeModels())
            ran.append(job["kind"])
        return ran
    return work
