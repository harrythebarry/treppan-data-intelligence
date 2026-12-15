"""What may leave for a language model, judged on the wire: every test counts the requests a stub transport receives.

A hosted model is asked only while the data is the sample ledger. Real data goes only to the gateway's approved model.
When the load cannot be read, nothing goes."""

import ast
from pathlib import Path

import anthropic
import httpx
import httpx2
import pytest
from pydantic import SecretStr
from sqlalchemy import text

import app.ai as ai
from app.contracts import RouteDecision
from app.errors import ModelUnavailable
from app.modules.ask import egress
from app.modules.ask.settings import ask_settings

APP = Path(ai.__file__).parent
GATEWAY = "https://gateway.example/v1"
HOSTED = "https://hosted.example/v1"


def clear():
    for accessor in (ai.chat_client, ai.claude_client, ai.embedding_client):
        accessor.cache_clear()


@pytest.fixture
def wire(database, monkeypatch):
    """Every request that reaches either provider's transport."""
    from app.config import settings

    sent, cfg = [], settings()
    for name, value in {"model_provider": "openai", "model_base_url": HOSTED, "model_api_key": SecretStr("not-a-key"),
                        "model_chat": "hosted-model", "model_use_responses_api": False, "model_embedding": "embedding-model",
                        "model_embedding_base_url": HOSTED, "anthropic_api_key": SecretStr("not-a-key"),
                        "model_embedding_api_key": SecretStr("not-a-key"), "model_gateway_url": GATEWAY}.items():
        monkeypatch.setattr(cfg, name, value)

    def openai(request):
        sent.append(str(request.url))
        return httpx.Response(500, json={"error": {"message": "stub"}})

    def claude(request):
        sent.append(str(request.url))
        return httpx2.Response(500, json={"type": "error", "error": {"type": "api_error", "message": "stub"}})

    plain = httpx.Client(transport=httpx.MockTransport(openai))
    chat, embeddings, sdk = ai.ChatOpenAI, ai.OpenAIEmbeddings, anthropic.Anthropic
    monkeypatch.setattr(ai, "ChatOpenAI", lambda **kw: chat(**kw | {"max_retries": 0}, http_client=plain))
    monkeypatch.setattr(ai, "OpenAIEmbeddings",
                        lambda **kw: embeddings(**kw | {"max_retries": 0}, http_client=plain))
    monkeypatch.setattr(ai.anthropic, "Anthropic", lambda **kw: sdk(**kw | {
        "max_retries": 0, "http_client": anthropic.DefaultHttpxClient(transport=httpx2.MockTransport(claude))}))
    clear()
    yield sent
    clear()


@pytest.fixture
def real_load(database):
    """Makes the active load a real one, and puts the sample back."""
    from app.db import engine

    changed = []

    def activate():
        with engine("admin").begin() as conn:
            id_, quality = conn.execute(text("""SELECT b.id, b.quality::text FROM ops.active_publication a
                JOIN ops.publications p ON p.id=a.publication_id JOIN ops.batches b ON b.id=p.batch_id""")).one()
            changed.append((id_, quality))
            conn.execute(text("UPDATE ops.batches SET quality = (quality::jsonb - 'sample') WHERE id=:id"), {"id": id_})

    yield activate
    with engine("admin").begin() as conn:
        for id_, quality in changed:
            conn.execute(text("UPDATE ops.batches SET quality = CAST(:q AS jsonb) WHERE id=:id"),
                         {"id": id_, "q": quality})


def models(provider):
    from app.config import settings

    settings().model_provider = provider
    return ai.AzureModels()


PATHS = {
    "openai, structured": ("openai", lambda m: m.structured(RouteDecision, "Classify.", {"question": "Cash?"})),
    "openai, streamed": ("openai", lambda m: m.stream_narrative("Explain.", {"rows": []}, lambda part: None)),
    "claude, structured": ("anthropic", lambda m: m.structured(RouteDecision, "Classify.", {"question": "Cash?"})),
    "claude, streamed": ("anthropic", lambda m: m.stream_narrative("Explain.", {"rows": []}, lambda part: None)),
    "embedding documents": ("openai", lambda m: m.embed_documents(["a note"])),
    "embedding a question": ("openai", lambda m: m.embed_query("a question")),
}


@pytest.mark.parametrize("path", PATHS)
def test_on_the_sample_ledger_every_path_may_reach_a_hosted_model(wire, path):
    provider, send = PATHS[path]
    with pytest.raises(Exception) as stub:
        send(models(provider))
    assert not isinstance(stub.value, egress.NotForThisData)
    assert len(wire) >= 1, "the stub transport must be what stopped it, or the refusals below prove nothing"


@pytest.mark.parametrize("path", PATHS)
def test_on_a_real_load_no_path_reaches_a_hosted_model(wire, real_load, path):
    provider, send = PATHS[path]
    real_load()
    with pytest.raises(ModelUnavailable) as refused:
        send(models(provider))
    assert refused.value.code == "data_unavailable"
    assert refused.value.message == "The model is not available for this data."
    assert wire == []


@pytest.mark.parametrize("path", PATHS)
def test_a_client_already_in_hand_is_refused_once_a_real_load_is_activated(wire, real_load, path):
    """A worker that has answered questions on the sample all day must stop at the next question."""
    provider, send = PATHS[path]
    worker = models(provider)
    with pytest.raises(Exception):
        send(worker)
    before = len(wire)
    assert before
    real_load()
    with pytest.raises(egress.NotForThisData):
        send(worker)
    assert len(wire) == before


@pytest.mark.parametrize("path", PATHS)
def test_a_load_that_cannot_be_read_is_refused(wire, monkeypatch, path):
    def broken(*_args, **_kwargs):
        raise OSError("no database")

    monkeypatch.setattr("app.db.one", broken)
    provider, send = PATHS[path]
    with pytest.raises(egress.NotForThisData):
        send(models(provider))
    assert wire == []


@pytest.mark.parametrize("accessor", ["chat_client", "claude_client", "embedding_client"])
def test_the_client_itself_cannot_be_had_on_a_real_load(wire, real_load, accessor):
    real_load()
    with pytest.raises(egress.NotForThisData):
        getattr(ai, accessor)()


def test_no_load_at_all_and_a_flag_that_is_not_true_both_count_as_real(database, monkeypatch):
    for row in (None, {"active": None, "others": 0}, {"active": False, "others": 0}, {"active": True, "others": 1}):
        monkeypatch.setattr("app.db.one", lambda *_a, _row=row, **_k: _row)
        assert not egress.allowed("chat")


def test_the_model_the_gateway_is_approved_for_reads_real_data(wire, real_load, monkeypatch):
    from app.config import settings

    cfg = settings()
    for name, value in {"model_base_url": GATEWAY + "/", "model_chat": "local-model",
                        "model_embedding_base_url": GATEWAY, "model_embedding": "local-embedding"}.items():
        monkeypatch.setattr(cfg, name, value)
    monkeypatch.setattr(ask_settings(), "approved_local_models", ["local-model", "local-embedding"])
    real_load()
    for name in ("openai, structured", "openai, streamed", "embedding documents", "embedding a question"):
        with pytest.raises(Exception) as stub:
            PATHS[name][1](models("openai"))
        assert not isinstance(stub.value, egress.NotForThisData), name
    assert wire and all(url.startswith(GATEWAY) for url in wire)


@pytest.mark.parametrize("change", [
    {"model_chat": "hosted-on-the-gateway"},                          # on the gateway, not approved
    {"model_base_url": "https://gateway.example.evil.example/v1"},    # a name that only starts the same
    {"model_base_url": "https://gateway.example/v10"},                # a path that only starts the same
    {"model_base_url": "http://gateway.example/v1"},
    {"model_gateway_url": ""},
    {"model_provider": "anthropic"},
])
def test_approval_is_for_one_model_on_one_gateway(wire, real_load, monkeypatch, change):
    from app.config import settings

    cfg = settings()
    for name, value in ({"model_base_url": GATEWAY, "model_chat": "local-model"} | change).items():
        monkeypatch.setattr(cfg, name, value)
    monkeypatch.setattr(ask_settings(), "approved_local_models", ["local-model"])
    real_load()
    assert not egress.allowed("chat")


def test_nothing_is_approved_until_someone_names_it(monkeypatch):
    from app.modules.ask.settings import AskSettings

    for key in ("ASK_CERTIFIED_ONLY", "ASK_APPROVED_LOCAL_MODELS", "ASK_ASSISTANT_IS_LOCAL"):
        monkeypatch.delenv(key, raising=False)
    fresh = AskSettings(_env_file=None)
    assert fresh.approved_local_models == [] and fresh.assistant_is_local is False


def test_certified_only_turns_the_model_off_even_where_it_is_allowed(wire, monkeypatch):
    assert egress.model_ready()
    monkeypatch.setattr(ask_settings(), "certified_only", True)
    assert not egress.model_ready()


def test_an_assistant_reads_real_data_only_when_the_operator_says_it_is_local(database, real_load, monkeypatch):
    egress.check_assistant()
    real_load()
    with pytest.raises(egress.NotForThisData):
        egress.check_assistant()
    monkeypatch.setattr(ask_settings(), "assistant_is_local", True)
    egress.check_assistant()


# -- one place ------------------------------------------------------------------------------------
SDKS = {"openai", "anthropic", "langchain_openai", "langchain_anthropic", "langchain", "langchain_core",
        "litellm", "boto3", "cohere", "mistralai", "ollama", "transformers", "tiktoken", "google"}
MODEL_PATHS = ("chat/completions", "/v1/messages", "/v1/embeddings", "/v1/responses", "api.openai.com", "api.anthropic.com",
               "generativelanguage.googleapis.com")


def sends_to_a_model(source: str) -> list[str]:
    """What in a file could reach a model: a model SDK imported in any way, or a model's address."""
    out = []
    for node in ast.walk(ast.parse(source)):
        names = ([a.name for a in node.names] if isinstance(node, ast.Import)
                 else [node.module] if isinstance(node, ast.ImportFrom) and node.module and not node.level else [])
        if isinstance(node, ast.Call) and node.args and isinstance(node.args[0], ast.Constant):
            called = getattr(node.func, "attr", getattr(node.func, "id", ""))
            if called in ("import_module", "__import__"):
                names = [str(node.args[0].value)]
        out += [n for n in names if n.split(".")[0] in SDKS]
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            out += [p for p in MODEL_PATHS if p in node.value]
    return out


def test_no_other_file_under_the_engine_can_build_a_model_client():
    found = {str(f.relative_to(APP)): hit for f in sorted(APP.rglob("*.py"))
             if f != APP / "ai.py" and (hit := sends_to_a_model(f.read_text(encoding="utf-8")))}
    assert not found, f"only app/ai.py may reach a model, where egress.check stands: {found}"


@pytest.mark.parametrize("source", ["import openai", "from langchain_openai import ChatOpenAI as X",
                                    "def f():\n    import anthropic.types", "__import__('openai')",
                                    "url = 'https://x.example/v1/chat/completions'"])
def test_the_scan_sees_a_second_client(source):
    assert sends_to_a_model(source)


def test_every_client_in_the_one_file_is_built_behind_the_rule():
    """In app/ai.py itself: each constructor is called once, inside an accessor that asks first."""
    tree, built = ast.parse((APP / "ai.py").read_text(encoding="utf-8")), {}
    for function in [n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)]:
        for call in [n for n in ast.walk(function) if isinstance(n, ast.Call)]:
            name = getattr(call.func, "id", getattr(call.func, "attr", ""))
            if name in ("ChatOpenAI", "OpenAIEmbeddings", "Anthropic", "AsyncAnthropic", "OpenAI", "AsyncOpenAI"):
                guards = [d for d in function.decorator_list if isinstance(d, ast.Call)
                          and getattr(d.func, "id", "") == "allowed_now"]
                built[function.name] = bool(guards)
    assert built == {"chat_client": True, "claude_client": True, "embedding_client": True}



def test_the_status_says_a_model_is_ready_only_when_it_may_be_used_on_the_live_data(client, monkeypatch):
    from app.config import settings
    from app.modules.ask import egress
    from tests.conftest import as_persona

    monkeypatch.setattr(type(settings()), "chat_configured", property(lambda self: True))

    def ready():
        return client.get("/api/v1/data/status", headers=as_persona("cfo")).json()["ai"]["chat_configured"]

    monkeypatch.setattr(egress, "only_sample_data", lambda: True)
    assert ready() is True
    monkeypatch.setattr(egress, "only_sample_data", lambda: False)
    assert ready() is False
