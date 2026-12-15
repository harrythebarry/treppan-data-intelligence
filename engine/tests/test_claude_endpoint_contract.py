"""Claude through the Anthropic SDK, on a mocked HTTP transport. No request reaches Anthropic."""

import json

import anthropic
import httpx2
import pytest
from pydantic import SecretStr

from app.contracts import AnalysisPlan, DashboardDraft, Narrative, RouteDecision

DECISION = {"intent": "analysis", "resolved_question": "Cash?", "clarification": None,
            "options": []}


@pytest.fixture(autouse=True)
def claude(monkeypatch):
    from app.ai import claude_client
    from app.config import settings

    cfg = settings()
    # These tests read no database; the rule itself is tested in tests/ask/test_egress.py.
    monkeypatch.setattr("app.modules.ask.egress.only_sample_data", lambda: True)
    monkeypatch.setattr(cfg, "model_provider", "anthropic")
    monkeypatch.setattr(cfg, "anthropic_api_key", SecretStr("test-only-not-a-real-key"))
    monkeypatch.setattr(cfg, "model_chat", "")
    monkeypatch.setattr(cfg, "model_effort", "medium")
    claude_client.cache_clear()
    yield cfg
    claude_client.cache_clear()


def mocked(monkeypatch, respond):
    import app.ai as ai

    client = anthropic.Anthropic(
        api_key="test-only-not-a-real-key", max_retries=0,
        http_client=anthropic.DefaultHttpxClient(transport=httpx2.MockTransport(respond)))
    monkeypatch.setattr(ai, "claude_client", lambda: client)


def message(content, stop_reason="end_turn", usage=None):
    return {"id": "msg_fixture", "type": "message", "role": "assistant",
            "model": "claude-opus-5-5", "content": content, "stop_reason": stop_reason,
            "stop_sequence": None,
            "usage": usage or {"input_tokens": 30, "output_tokens": 10,
                               "cache_creation_input_tokens": 0,
                               "cache_read_input_tokens": 0}}


def text(payload):
    return {"type": "text", "text": payload if isinstance(payload, str) else json.dumps(payload)}


def closed(node):
    """Every object closed with every field required, and no constraint the API rejects."""
    if isinstance(node, dict):
        if node.get("type") == "object":
            assert node.get("additionalProperties") is False
            assert node.get("required") == list(node.get("properties", {}))
        assert not {"maxLength", "minLength", "maximum", "minimum"} & set(node)
        for value in node.values():
            closed(value)
    elif isinstance(node, list):
        for value in node:
            closed(value)


def test_settings_choose_claude_and_its_default_model(claude):
    assert claude.chat_configured and claude.chat_model == "claude-opus-5-5"
    assert claude.model_endpoint_label == "Anthropic API (claude-opus-5-5)"
    claude.model_chat = "claude-sonnet-5-5"
    assert claude.chat_model == "claude-sonnet-5-5"


def test_missing_key_names_the_variable_to_set(monkeypatch, claude):
    from app.ai import AzureModels
    from app.errors import ModelUnavailable

    monkeypatch.setattr(claude, "anthropic_api_key", SecretStr(""))
    assert not claude.chat_configured
    with pytest.raises(ModelUnavailable) as error:
        AzureModels().require_chat()
    assert "ANTHROPIC_API_KEY" in error.value.message


def test_structured_request_shape_and_usage(monkeypatch):
    import app.ai as ai

    seen = []

    def respond(request):
        body = json.loads(request.content)
        seen.append(body)
        assert request.url.path == "/v1/messages"
        assert request.headers["x-api-key"] == "test-only-not-a-real-key"
        assert "server-side-fallback-2026-07-01" in request.headers["anthropic-beta"]
        assert body["model"] == "claude-opus-5-5" and body["fallbacks"] == "default"
        assert body["max_tokens"] == 16000 and "thinking" not in body
        assert body["output_config"]["effort"] == "medium"
        assert body["output_config"]["format"]["type"] == "json_schema"
        closed(body["output_config"]["format"]["schema"])
        assert body["system"][0]["cache_control"] == {"type": "ephemeral"}
        assert json.loads(body["messages"][0]["content"]) == {"question": "Cash?"}
        return httpx2.Response(200, json=message(
            [{"type": "thinking", "thinking": "", "signature": "sig"}, text(DECISION)],
            usage={"input_tokens": 30, "output_tokens": 10,
                   "cache_creation_input_tokens": 5, "cache_read_input_tokens": 100}))

    mocked(monkeypatch, respond)
    model = ai.AzureModels()
    decision = model.structured(RouteDecision, "Classify.", {"question": "Cash?"})
    assert decision.intent == "analysis" and len(seen) == 1
    assert model.usage == {"input_tokens": 135, "output_tokens": 10, "embedding_calls": 0}


def test_wire_models_reach_the_app_types(monkeypatch):
    import app.ai as ai

    plan = {"title": "Cash", "route": "certified", "clarification": None, "options": [],
            "requests": [{"measures": ["AR_OPEN"], "group_by": [],
                          "filters": [{"dimension": "project", "values": ["Lake Central"]}],
                          "period": None, "sort": None, "limit": None, "chart": None,
                          "title": None}],
            "queries": [], "charts": []}
    dashboard = {"title": "Receivables", "description": None, "default_period": None,
                 "page_filters": [], "panels": [], "omitted": [],
                 "sections": [{"title": "Position", "description": None,
                               "tiles": [{"measure": "AR_OPEN", "label": None, "period": None,
                                          "filters": []}],
                               "charts": []}]}

    def respond(request):
        system = json.loads(request.content)["system"][0]["text"]
        return httpx2.Response(200, json=message([text(plan if "Plan" in system
                                                       else dashboard)]))

    mocked(monkeypatch, respond)
    result = ai.AzureModels().structured(AnalysisPlan, "Plan.", {})
    assert result.requests[0].filters == {"project": ["Lake Central"]}
    draft = ai.AzureModels().structured(DashboardDraft, "Design.", {})
    assert draft.spec.sections[0].tiles[0].measure == "AR_OPEN"


def test_an_answer_continued_by_a_fallback_model_is_joined(monkeypatch):
    import app.ai as ai

    whole = json.dumps(DECISION)
    fallback = {"type": "fallback", "from": {"model": "claude-opus-5-5"},
                "to": {"model": "claude-opus-5"},
                "trigger": {"type": "refusal", "category": None}}
    mocked(monkeypatch, lambda request: httpx2.Response(200, json=message(
        [text(whole[:20]), fallback, text(whole[20:])])))
    decision = ai.AzureModels().structured(RouteDecision, "Classify.", {})
    assert decision.resolved_question == "Cash?"


@pytest.mark.parametrize("stop_reason, code", [("refusal", "model_refused"),
                                               ("max_tokens", "invalid_model_output")])
def test_stop_reason_is_checked_before_the_answer(monkeypatch, stop_reason, code):
    import app.ai as ai
    from app.errors import ServiceError

    mocked(monkeypatch, lambda request: httpx2.Response(200, json=message(
        [text('{"intent": "anal')], stop_reason=stop_reason)))
    model = ai.AzureModels()
    with pytest.raises(ServiceError) as error:
        model.structured(RouteDecision, "Classify.", {})
    assert error.value.code == code
    assert model.usage["output_tokens"] == 10  # billed even when declined


@pytest.mark.parametrize("status, code", [(429, "model_rate_limit"), (529, "model_rate_limit"),
                                          (500, "model_request_failed")])
def test_errors_map_to_retryable_codes(monkeypatch, status, code):
    import app.ai as ai
    from app.errors import ServiceError

    mocked(monkeypatch, lambda request: httpx2.Response(status, json={
        "type": "error", "error": {"type": "overloaded_error", "message": "x"}}))
    with pytest.raises(ServiceError) as error:
        ai.AzureModels().structured(RouteDecision, "Classify.", {})
    assert error.value.code == code


def test_a_rejected_request_gives_anthropics_reason(monkeypatch):
    import app.ai as ai
    from app.errors import ServiceError

    mocked(monkeypatch, lambda request: httpx2.Response(400, json={
        "type": "error", "error": {"type": "invalid_request_error",
                                   "message": "Schema is too complex."}}))
    with pytest.raises(ServiceError) as error:
        ai.AzureModels().structured(DashboardDraft, "Design.", {})
    assert error.value.code == "model_request_failed"
    assert error.value.message == "Anthropic rejected the request: Schema is too complex."


@pytest.mark.parametrize("schema", [AnalysisPlan, DashboardDraft, Narrative, RouteDecision])
def test_every_schema_sent_to_claude_stays_inside_the_documented_limits(schema):
    """Anthropic allows 24 optional fields and 16 union-typed fields per request, and beyond
    that a grammar-size limit no request reveals until it fails. Sending no optional field at
    all is what brought the dashboard schema inside it."""
    import app.ai as ai

    sent = ai.claude_request("System.", {}, ai.WIRE.get(schema, schema))
    found = {"optional": 0, "unions": 0}

    def walk(node):
        if isinstance(node, dict):
            if isinstance(node.get("properties"), dict):
                found["optional"] += len(set(node["properties"]) - set(node["required"]))
            if "anyOf" in node or isinstance(node.get("type"), list):
                found["unions"] += 1
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    walk(sent["output_config"]["format"]["schema"])
    assert found["optional"] == 0 and found["unions"] <= 16


def test_a_refused_key_says_which_variable(monkeypatch):
    import app.ai as ai
    from app.errors import ModelUnavailable

    mocked(monkeypatch, lambda request: httpx2.Response(401, json={
        "type": "error", "error": {"type": "authentication_error", "message": "invalid x-api-key"}}))
    with pytest.raises(ModelUnavailable) as error:
        ai.AzureModels().structured(RouteDecision, "Classify.", {})
    assert "ANTHROPIC_API_KEY" in error.value.message


def sse(events):
    return "".join(f"event: {e['type']}\ndata: {json.dumps(e)}\n\n" for e in events)


def narrative_stream(chunks, stop_reason="end_turn"):
    start = message([], stop_reason=None)
    events = [{"type": "message_start", "message": start},
              {"type": "content_block_start", "index": 0,
               "content_block": {"type": "text", "text": ""}}]
    events += [{"type": "content_block_delta", "index": 0,
                "delta": {"type": "text_delta", "text": c}} for c in chunks]
    events += [{"type": "content_block_stop", "index": 0},
               {"type": "message_delta", "delta": {"stop_reason": stop_reason,
                                                   "stop_sequence": None},
                "usage": {"output_tokens": 42}},
               {"type": "message_stop"}]
    return httpx2.Response(200, headers={"content-type": "text/event-stream"},
                           content=sse(events).encode())


def test_streamed_narrative_releases_complete_sections(monkeypatch):
    import app.ai as ai

    whole = json.dumps({"headline": "Cash is up", "paragraphs": ["First.", "Second."],
                        "observations": [], "suggested_questions": [], "caveats": []})
    chunks = [whole[i:i + 9] for i in range(0, len(whole), 9)]

    def respond(request):
        body = json.loads(request.content)
        assert body["stream"] is True and body["fallbacks"] == "default"
        closed(body["output_config"]["format"]["schema"])
        return narrative_stream(chunks)

    mocked(monkeypatch, respond)
    partials = []
    model = ai.AzureModels()
    result = model.stream_narrative("Explain.", {}, partials.append)
    assert isinstance(result, Narrative) and result.paragraphs == ["First.", "Second."]
    assert partials[0].headline == "Cash is up" and partials[-1].paragraphs == result.paragraphs
    assert model.usage["output_tokens"] == 42


def test_a_stream_declined_midway_is_not_published_as_complete(monkeypatch):
    import app.ai as ai
    from app.errors import ServiceError

    mocked(monkeypatch, lambda request: narrative_stream(['{"headline": "Ca'],
                                                         stop_reason="refusal"))
    with pytest.raises(ServiceError) as error:
        ai.AzureModels().stream_narrative("Explain.", {}, lambda partial: None)
    assert error.value.code == "model_refused"
