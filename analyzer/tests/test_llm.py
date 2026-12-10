from types import SimpleNamespace

import anthropic
import httpx

from app.config import AnalysisLimits, LlmSettings
from app.llm.base import API_SCHEMA, redact
from app.llm.explain import build_context, validate_output
from app.llm.providers import AnthropicProvider, FakeProvider, estimate_cost, provider_from_settings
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


class FakeMessages:
    def __init__(self, response=None, error=None):
        self.response, self.error, self.kwargs = response, error, None

    def create(self, **kwargs):
        self.kwargs = kwargs
        if self.error:
            raise self.error
        return self.response


def anthropic_provider(messages):
    client = SimpleNamespace(beta=SimpleNamespace(messages=messages))
    return AnthropicProvider(LlmSettings(enabled=True, provider="anthropic"), client=client)


def response(text, stop="end_turn"):
    return SimpleNamespace(
        model="claude-opus-5-5",
        stop_reason=stop,
        usage=SimpleNamespace(input_tokens=1000, output_tokens=200),
        content=[SimpleNamespace(type="text", text=text)],
    )


def test_anthropic_provider_requests_structured_output_and_parses_usage():
    messages = FakeMessages(response('{"hypotheses": []}'))
    call_result = anthropic_provider(messages).explain(context())
    assert call_result.status == "SUCCEEDED" and call_result.output == {"hypotheses": []}
    assert messages.kwargs["model"] == "claude-opus-5-5"
    assert messages.kwargs["output_config"]["format"]["type"] == "json_schema"
    assert call_result.estimated_cost_usd == estimate_cost("claude-opus-5-5", 1000, 200) == 0.008


def test_anthropic_provider_refusal_and_api_errors_fail_closed():
    assert (
        anthropic_provider(FakeMessages(response("{}", stop="refusal"))).explain(context()).status == "FAILED"
    )
    error = anthropic.APIConnectionError(request=httpx.Request("POST", "https://x"))
    assert anthropic_provider(FakeMessages(error=error)).explain(context()).status == "FAILED"
    assert (
        anthropic_provider(FakeMessages(response("not json"))).explain(context()).status == "REJECTED_OUTPUT"
    )
