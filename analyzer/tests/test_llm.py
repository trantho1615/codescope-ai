import json
from types import SimpleNamespace

import httpx
import pytest

from app.config import AnalysisLimits, LlmSettings
from app.llm.base import API_SCHEMA, redact
from app.llm.explain import build_context, validate_output
from app.llm.providers import (
    FakeProvider,
    OpenAICompatibleProvider,
    estimate_cost,
    provider_from_settings,
    validate_base_url,
)
from app.pipeline import analyze_artifacts
from factories import art, call, sym

EVENT = "00000000-0000-4000-8000-000000000002"
A, B = "p.A#a()", "p.B#b()"


def hypothesis(**overrides):
    item = {
        "title": "t",
        "hypothesis": "h",
        "affectedSymbols": [A],
        "suggestedTests": [],
        "supportingRefs": [A],
        "limitations": "l",
        "confidenceLabel": "HIGH",
    }
    return {"hypotheses": [{**item, **overrides}]}


def context():
    return {"changedSymbols": [{"key": A}], "impactPaths": [[A, B]], "staticFindings": [], "relatedTests": []}


def test_disabled_by_default_and_invalid_provider_rejected():
    assert provider_from_settings(LlmSettings()) is None
    try:
        provider_from_settings(LlmSettings(enabled=True, provider="other"))
    except ValueError:
        pass
    else:
        raise AssertionError("expected ValueError")


def test_redaction_removes_common_secret_shapes():
    text = redact("password=hunter2 ghp_" + "a" * 30 + " sk-" + "b" * 30 + " AKIAABCDEFGHIJKLMNOP")
    assert "hunter2" not in text and "ghp_" not in text and "sk-" not in text and "AKIA" not in text


def test_fabricated_references_or_schema_violations_reject_output():
    assert validate_output(hypothesis(), context())
    assert validate_output(hypothesis(affectedSymbols=["p.Made#up()"]), context()) is None
    assert validate_output(hypothesis(supportingRefs=[]), context()) is None
    assert validate_output({"hypotheses": [{"title": "x"}]}, context()) is None


def test_api_schema_drops_unsupported_limits_only():
    assert "maxItems" not in str(API_SCHEMA) and "maxLength" not in str(API_SCHEMA)
    assert API_SCHEMA["properties"]["hypotheses"]["items"]["additionalProperties"] is False


def test_context_never_contains_source_bodies():
    change = SimpleNamespace(key=A, change_type="MODIFY", old_signature="void a()", new_signature="void a()")
    ctx = build_context([change], [[A, B]], [{"title": "x"}], [])
    assert set(ctx) == {"changedSymbols", "impactPaths", "staticFindings", "relatedTests"}


def analyze(provider):
    base = art([sym(A), sym(B)], [call(B, A)])
    head = art([sym(A, body="v2"), sym(B)], [call(B, A)])
    return analyze_artifacts(base, head, event_id=EVENT, limits=AnalysisLimits(), provider=provider)


def test_llm_findings_are_hypotheses_and_invocation_is_recorded():
    result = analyze(FakeProvider())
    llm = [f for f in result["findings"] if f["source"] == "LLM"]
    assert llm and all(f["verificationStatus"] == "HYPOTHESIS" for f in llm)
    assert result["llmInvocations"][0]["status"] == "SUCCEEDED"


def test_rejected_llm_output_keeps_deterministic_report():
    result = analyze(FakeProvider(hypothesis(affectedSymbols=["p.Fake#x()"])))
    assert not [f for f in result["findings"] if f["source"] == "LLM"]
    assert result["llmInvocations"][0]["status"] == "REJECTED_OUTPUT"
    assert "LLM_REJECTED_OUTPUT" in result["warnings"]
    assert result["risk"] is not None


SETTINGS = LlmSettings(
    enabled=True,
    provider="openai-compatible",
    model="test-model",
    base_url="https://llm.example.test/v1",
    api_key="test-key",
    input_usd_per_mtok=4.0,
    output_usd_per_mtok=20.0,
)


def completion(content, finish="stop", refusal=None):
    return {
        "model": "test-model-2026",
        "choices": [{"finish_reason": finish, "message": {"content": content, "refusal": refusal}}],
        "usage": {"prompt_tokens": 1000, "completion_tokens": 200},
    }


def provider(handler, settings=SETTINGS):
    seen = {}

    def record(request):
        seen["request"] = request
        return handler(request)

    client = httpx.Client(transport=httpx.MockTransport(record))
    return OpenAICompatibleProvider(settings, client=client), seen


def test_provider_requests_structured_output_and_parses_usage():
    llm, seen = provider(lambda r: httpx.Response(200, json=completion('{"hypotheses": []}')))
    result = llm.explain(context())
    assert result.status == "SUCCEEDED" and result.output == {"hypotheses": []}
    assert result.model_id == "test-model-2026" and result.provider == "openai-compatible"
    assert result.estimated_cost_usd == estimate_cost(1000, 200, 4.0, 20.0) == 0.008
    request = seen["request"]
    assert str(request.url) == "https://llm.example.test/v1/chat/completions"
    assert request.headers["Authorization"] == "Bearer test-key"
    body = json.loads(request.content)
    assert body["model"] == "test-model" and body["response_format"]["type"] == "json_schema"
    assert body["response_format"]["json_schema"]["schema"] == API_SCHEMA


def test_cost_is_unknown_without_operator_prices():
    settings = LlmSettings(enabled=True, provider="openai-compatible", model="m", base_url="https://x.test")
    llm, _ = provider(lambda r: httpx.Response(200, json=completion('{"hypotheses": []}')), settings)
    assert llm.explain(context()).estimated_cost_usd is None


def test_refusal_truncation_errors_and_bad_json_fail_closed():
    cases = [
        (lambda r: httpx.Response(200, json=completion("{}", refusal="no")), "FAILED"),
        (lambda r: httpx.Response(200, json=completion("{}", finish="length")), "FAILED"),
        (lambda r: httpx.Response(500, json={"error": "boom"}), "FAILED"),
        (lambda r: httpx.Response(302, headers={"Location": "https://elsewhere.test/"}), "FAILED"),
        (lambda r: httpx.Response(200, text="not json"), "FAILED"),
        (lambda r: httpx.Response(200, json=completion("not json")), "REJECTED_OUTPUT"),
    ]
    for handler, expected in cases:
        llm, _ = provider(handler)
        assert llm.explain(context()).status == expected

    def unreachable(request):
        raise httpx.ConnectError("down", request=request)

    llm, _ = provider(unreachable)
    assert llm.explain(context()).status == "FAILED"


def test_base_url_must_be_https_or_loopback_and_model_is_required():
    assert validate_base_url("https://llm.example.test/v1/") == "https://llm.example.test/v1"
    assert validate_base_url("http://127.0.0.1:11434/v1") == "http://127.0.0.1:11434/v1"
    assert validate_base_url("http://localhost:8000/v1") == "http://localhost:8000/v1"
    bad_urls = [
        "http://llm.example.test/v1",
        "ftp://x.test",
        "https://user:pw@x.test",
        "https://x.test?k=1",
        "",
    ]
    for bad in bad_urls:
        with pytest.raises(ValueError):
            validate_base_url(bad)
    with pytest.raises(ValueError):
        OpenAICompatibleProvider(
            LlmSettings(enabled=True, provider="openai-compatible", base_url="https://x.test")
        )
