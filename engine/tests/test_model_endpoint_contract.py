"""Exercise the installed SDK on a mocked HTTP transport, never against a real endpoint.

Both paths are covered: the Responses API and chat completions, which local gateways serve.
"""

import json

import httpx
import pytest
from pydantic import SecretStr, ValidationError

from app.contracts import AnalysisPlan, DashboardDraft, QueryCandidate, RouteDecision

BASE = "https://fixture.example/openai/v1/"


@pytest.fixture(autouse=True)
def endpoint(monkeypatch):
    from app.ai import chat_client, embedding_client
    from app.config import settings

    cfg = settings()
    # These tests read no database; the rule itself is tested in tests/ask/test_egress.py.
    monkeypatch.setattr("app.modules.ask.egress.only_sample_data", lambda: True)
    monkeypatch.setattr(cfg, "model_provider", "openai")  # whatever the local .env chooses
    monkeypatch.setattr(cfg, "model_base_url", BASE)
    monkeypatch.setattr(cfg, "model_api_key", SecretStr("test-only-not-a-real-key"))
    monkeypatch.setattr(cfg, "model_chat", "fixture-model")
    monkeypatch.setattr(cfg, "model_embedding", "embedding-fixture")
    chat_client.cache_clear()
    embedding_client.cache_clear()
    yield cfg
    chat_client.cache_clear()
    embedding_client.cache_clear()


def closed_schema(node):
    if isinstance(node, dict):
        if node.get("type") == "object":
            assert node.get("additionalProperties") is False
            assert set(node.get("required", [])) == set(node.get("properties", {}))
        for value in node.values():
            closed_schema(value)
    elif isinstance(node, list):
        for value in node:
            closed_schema(value)


def responses_reply(payload):
    return httpx.Response(200, json={
        "id": "resp_fixture", "object": "response", "created_at": 1, "status": "completed",
        "model": "fixture-model",
        "output": [{"id": "msg_fixture", "type": "message", "status": "completed",
                    "role": "assistant",
                    "content": [{"type": "output_text", "text": json.dumps(payload),
                                 "annotations": []}]}],
        "usage": {"input_tokens": 30, "output_tokens": 10, "total_tokens": 40}})


def completions_reply(payload):
    return httpx.Response(200, json={
        "id": "chatcmpl_fixture", "object": "chat.completion", "created": 1,
        "model": "fixture-model",
        "choices": [{"index": 0, "finish_reason": "stop",
                     "message": {"role": "assistant", "content": json.dumps(payload),
                                 "refusal": None}}],
        "usage": {"prompt_tokens": 30, "completion_tokens": 10, "total_tokens": 40}})


def mocked(monkeypatch, respond):
    import app.ai as ai

    transport = httpx.Client(transport=httpx.MockTransport(respond))
    original = ai.ChatOpenAI
    monkeypatch.setattr(ai, "ChatOpenAI",
                        lambda **kwargs: original(**kwargs, http_client=transport))


def test_responses_api_request_and_structured_output(monkeypatch):
    import app.ai as ai

    requests = []

    def respond(request):
        requests.append(request)
        body = json.loads(request.content)
        assert request.url.path == "/openai/v1/responses"
        assert body["model"] == "fixture-model" and body["store"] is False
        assert body["text"]["format"]["type"] == "json_schema"
        return responses_reply({"intent": "analysis", "resolved_question": "Cash?",
                                "clarification": None, "options": []})

    mocked(monkeypatch, respond)
    model = ai.AzureModels()
    decision = model.structured(RouteDecision, "Classify.", {"question": "Cash?"})
    assert decision.intent == "analysis" and len(requests) == 1
    assert model.usage == {"input_tokens": 30, "output_tokens": 10, "embedding_calls": 0}


def test_chat_completions_when_the_responses_api_is_off(monkeypatch, endpoint):
    import app.ai as ai

    monkeypatch.setattr(endpoint, "model_use_responses_api", False)
    plan = {"title": "Cash", "route": "certified", "clarification": None, "options": [],
            "requests": [{"measures": ["AR_OPEN"], "group_by": [],
                          "filters": [{"dimension": "project", "values": ["Lake Central"]}],
                          "period": None, "sort": None, "limit": None, "chart": None,
                          "title": None}],
            "queries": [], "charts": []}

    def respond(request):
        body = json.loads(request.content)
        assert request.url.path == "/openai/v1/chat/completions"
        assert "store" not in body and body["model"] == "fixture-model"
        assert body["response_format"]["type"] == "json_schema"
        closed_schema(body["response_format"]["json_schema"]["schema"])
        return completions_reply(plan)

    mocked(monkeypatch, respond)
    result = ai.AzureModels().structured(AnalysisPlan, "Plan.", {"question": "AR?"})
    assert isinstance(result, AnalysisPlan)
    assert result.requests[0].filters == {"project": ["Lake Central"]}
    assert result.requests[0].metric_request() == {
        "measures": ["AR_OPEN"], "group_by": [], "filters": {"project": ["Lake Central"]}}


def test_plans_and_dashboards_use_closed_schemas(monkeypatch):
    import app.ai as ai

    candidate = {"sql": "SELECT COUNT(*) AS n FROM analytics.v_receivables WHERE "
                        "project_name=:project",
                 "parameters": [{"name": "project", "value": "Lake Central"}],
                 "purpose": "Count invoices"}
    dashboard = {"title": "Receivables", "description": None, "default_period": None,
                 "panels": [], "omitted": ["Headcount is not in the catalogue"],
                 "sections": [{"title": "Position", "description": None,
                               "tiles": [{"measure": "AR_OPEN", "label": None, "period": None,
                                          "filters": [{"dimension": "business",
                                                       "values": ["Development"]}]}],
                               "charts": []}]}

    def respond(request):
        fmt = json.loads(request.content)["text"]["format"]
        assert fmt["strict"] is True
        closed_schema(fmt["schema"])
        return responses_reply({
            "ModelPlan": {"title": "Count", "route": "exploratory", "clarification": None,
                          "options": [], "requests": [], "queries": [candidate],
                          "charts": []},
            "ModelQuery": candidate, "ModelDashboard": dashboard}[fmt["name"]])

    mocked(monkeypatch, respond)
    plan = ai.AzureModels().structured(AnalysisPlan, "Plan.", {})
    assert plan.queries[0].parameters == {"project": "Lake Central"}
    repaired = ai.AzureModels().structured(QueryCandidate, "Repair.", {})
    assert repaired.parameters == {"project": "Lake Central"}
    draft = ai.AzureModels().structured(DashboardDraft, "Design.", {})
    assert draft.spec.sections[0].tiles[0].filters == {"business": ["Development"]}
    assert draft.omitted == ["Headcount is not in the catalogue"]


def test_errors_name_the_model_endpoint_not_a_vendor(monkeypatch):
    import app.ai as ai
    from app.errors import ServiceError

    mocked(monkeypatch, lambda request: httpx.Response(500, json={"error": {"message": "x"}}))
    with pytest.raises(ServiceError) as error:
        ai.AzureModels().structured(RouteDecision, "Classify.", {"question": "Cash?"})
    assert error.value.code == "model_request_failed"
    assert "Azure" not in error.value.message


def test_embedding_request_uses_the_configured_model_and_dimensions(monkeypatch):
    import app.ai as ai

    def respond(request):
        body = json.loads(request.content)
        assert request.url.path == "/openai/v1/embeddings"
        assert body["model"] == "embedding-fixture" and body["dimensions"] == 3072
        return httpx.Response(200, json={
            "object": "list", "model": "embedding-fixture",
            "data": [{"index": 0, "object": "embedding", "embedding": [1.0] + [0.0] * 3071}],
            "usage": {"prompt_tokens": 4, "total_tokens": 4}})

    transport = httpx.Client(transport=httpx.MockTransport(respond))
    original = ai.OpenAIEmbeddings
    monkeypatch.setattr(ai, "OpenAIEmbeddings",
                        lambda **kwargs: original(**kwargs, http_client=transport))
    model = ai.AzureModels()
    assert len(model.embed_documents(["Approved context"])[0]) == 3072
    assert model.usage["embedding_calls"] == 1
    assert model.embedding_model_id.startswith("model:")


QUERY_INSTRUCTION = "Represent this sentence for searching relevant passages:"


def local_embeddings(monkeypatch, endpoint, respond):
    """Ollama on this machine: its own URL, no key, a 1,024-dimension model."""
    import app.ai as ai

    monkeypatch.setattr(endpoint, "model_api_key", SecretStr(""))
    monkeypatch.setattr(endpoint, "model_embedding_base_url", "http://127.0.0.1:11434/v1/")
    monkeypatch.setattr(endpoint, "model_embedding", "mxbai-embed-large")
    monkeypatch.setattr(endpoint, "embedding_dimensions", 1024)
    monkeypatch.setattr(endpoint, "model_embedding_query_prefix", QUERY_INSTRUCTION)
    transport = httpx.Client(transport=httpx.MockTransport(respond))
    original = ai.OpenAIEmbeddings
    monkeypatch.setattr(ai, "OpenAIEmbeddings",
                        lambda **kwargs: original(**kwargs, http_client=transport))
    return ai.AzureModels()


def embeddings_reply(count, size):
    return httpx.Response(200, json={
        "object": "list", "model": "mxbai-embed-large",
        "data": [{"index": i, "object": "embedding", "embedding": [0.5] * size}
                 for i in range(count)],
        "usage": {"prompt_tokens": 4, "total_tokens": 4}})


def test_a_local_embedding_server_needs_no_key_and_gets_the_query_instruction(
        monkeypatch, endpoint):
    inputs = []

    def respond(request):
        body = json.loads(request.content)
        assert request.url.host == "127.0.0.1" and request.url.path == "/v1/embeddings"
        assert body["model"] == "mxbai-embed-large" and body["dimensions"] == 1024
        assert "test-only" not in request.headers["authorization"]
        inputs.append(body["input"])
        return embeddings_reply(len(body["input"]), 1024)

    model = local_embeddings(monkeypatch, endpoint, respond)
    assert endpoint.embeddings_configured
    assert endpoint.embedding_endpoint_label == (
        "127.0.0.1:11434 (mxbai-embed-large, 1024 dimensions)")
    assert len(model.embed_documents(["Days sales outstanding"])[0]) == 1024
    assert len(model.embed_query("How long do customers take to pay?")) == 1024
    assert inputs == [["Days sales outstanding"],
                      [QUERY_INSTRUCTION + " How long do customers take to pay?"]]
    assert model.embedding_model_id.endswith(":mxbai-embed-large:1024")


AZURE_V1 = "https://treppan-fixture.openai.azure.com/openai/v1/"


@pytest.mark.parametrize("copied", [
    "https://treppan-fixture.openai.azure.com",
    "https://treppan-fixture.openai.azure.com/",
    " https://treppan-fixture.openai.azure.com/openai/v1/embeddings ",
    "https://treppan-fixture.openai.azure.com/openai/deployments/text-embedding-3-large/"
    "embeddings?api-version=2024-02-01",
])
def test_the_azure_endpoint_is_read_as_its_v1_api(copied):
    from app.config import Settings

    assert Settings.azure_v1_url(copied) == AZURE_V1


def test_azure_embeddings_use_the_resource_endpoint_and_only_its_key(monkeypatch, endpoint):
    """AZURE_OPENAI_ENDPOINT and AZURE_OPENAI_API_KEY serve text-embedding-3-large, with no
    query instruction; the chat key is never sent to Azure."""
    import app.ai as ai

    inputs = []

    def respond(request):
        body = json.loads(request.content)
        assert request.url.host == "treppan-fixture.openai.azure.com"
        assert request.url.path == "/openai/v1/embeddings"
        assert request.headers["authorization"] == "Bearer azure-test-only"
        assert body["model"] == "text-embedding-3-large" and body["dimensions"] == 3072
        inputs.append(body["input"])
        return embeddings_reply(len(body["input"]), 3072)

    monkeypatch.setattr(endpoint, "azure_openai_endpoint", AZURE_V1)
    monkeypatch.setattr(endpoint, "azure_openai_api_key", SecretStr("azure-test-only"))
    monkeypatch.setattr(endpoint, "model_embedding", "text-embedding-3-large")
    transport = httpx.Client(transport=httpx.MockTransport(respond))
    original = ai.OpenAIEmbeddings
    monkeypatch.setattr(ai, "OpenAIEmbeddings",
                        lambda **kwargs: original(**kwargs, http_client=transport))
    model = ai.AzureModels()
    assert endpoint.embeddings_configured
    assert endpoint.embedding_endpoint_label == (
        "treppan-fixture.openai.azure.com (text-embedding-3-large, 3072 dimensions)")
    assert len(model.embed_query("How long do buyers take to pay?")) == 3072
    assert inputs == [["How long do buyers take to pay?"]]
    assert model.embedding_model_id.endswith(":text-embedding-3-large:3072")

    monkeypatch.setattr(endpoint, "azure_openai_api_key", SecretStr(""))
    assert not endpoint.embeddings_configured and endpoint.embedding_api_key == ""
    # MODEL_EMBEDDING_BASE_URL still names another endpoint when it is set.
    monkeypatch.setattr(endpoint, "model_embedding_base_url", "http://127.0.0.1:11434/v1/")
    assert not endpoint.azure_embeddings
    assert endpoint.embedding_base_url == "http://127.0.0.1:11434/v1/"


def test_an_embedding_of_the_wrong_size_is_refused(monkeypatch, endpoint):
    from app.errors import ModelUnavailable

    model = local_embeddings(monkeypatch, endpoint,
                             lambda request: embeddings_reply(1, 768))
    with pytest.raises(ModelUnavailable, match="dimensions"):
        model.embed_documents(["Days sales outstanding"])


def test_missing_key_has_an_explicit_failure(monkeypatch, endpoint):
    from app.ai import AzureModels
    from app.errors import ModelUnavailable

    monkeypatch.setattr(endpoint, "model_api_key", SecretStr(""))
    with pytest.raises(ModelUnavailable) as error:
        AzureModels().require_chat()
    assert "model endpoint" in error.value.message


def test_model_parameters_cannot_silently_overwrite_duplicates():
    from app.ai import ModelQuery

    with pytest.raises(ValidationError, match="unique"):
        ModelQuery(sql="SELECT 1", purpose="Test", parameters=[
            {"name": "project", "value": "A"}, {"name": "project", "value": "B"}])


def test_sdk_base_url_normalises_operation_urls():
    from app.config import Settings

    for url in ("https://fixture.example/openai/v1/responses",
                "https://fixture.example/openai/v1/embeddings/",
                "https://fixture.example/openai/v1/"):
        assert Settings.sdk_base_url(url) == "https://fixture.example/openai/v1/"
    assert Settings.sdk_base_url("") == ""
