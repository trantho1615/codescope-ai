import json
from types import SimpleNamespace

import httpx
import pytest

from app.config import AnalysisLimits, LlmSettings, excluded_paths, llm_settings
from app.llm import check
from app.llm.base import redact
from app.llm.explain import build_context, validate_output
from app.llm.providers import (
    ChatCompletionsProvider,
    FakeProvider,
    estimate_cost,
    provider_from_settings,
    validate_base_url,
)
from app.pipeline import analyze_artifacts
from factories import art, call, sym

EVENT = "00000000-0000-4000-8000-000000000002"
A, B, T = "p.A#a()", "p.B#b()", "p.ATest#t()"


def hypothesis(**overrides):
    item = {
        "title": "t",
        "hypothesis": "h",
        "affectedSymbols": ["S1"],
        "suggestedTests": [],
        "supportingRefs": ["S1"],
        "limitations": "l",
        "confidenceLabel": "HIGH",
    }
    return {"hypotheses": [{**item, **overrides}]}


def change(key=A, old="void a()", new="void a()"):
    return SimpleNamespace(key=key, change_type="MODIFY", old_signature=old, new_signature=new)


def context(tests=(T,)):
    return build_context([change()], [[A, B]], [{"title": "x"}], list(tests))[0]


def test_disabled_by_default_and_invalid_provider_rejected():
    assert provider_from_settings(LlmSettings()) is None
    with pytest.raises(ValueError):
        provider_from_settings(LlmSettings(enabled=True, provider="other"))


def test_profiles_need_only_a_model_and_a_key(monkeypatch):
    for name in ("CLOUD_BASE_URL", "LOCAL_BASE_URL", "LOCAL_API_KEY", "CLOUD_INPUT_USD_PER_MTOK"):
        monkeypatch.setenv(f"LLM_{name}", "")  # compose passes unset variables as empty strings
    monkeypatch.setenv("LLM_CLOUD_MODEL", "big")
    monkeypatch.setenv("LLM_CLOUD_API_KEY", "k")
    monkeypatch.setenv("LLM_LOCAL_MODEL", "small")
    monkeypatch.setenv("LLM_PROVIDER", "cloud")
    monkeypatch.setenv("LLM_ENABLED", "false")
    assert provider_from_settings(llm_settings()) is None
    monkeypatch.setenv("LLM_ENABLED", "true")
    cloud = provider_from_settings(llm_settings())
    assert (cloud.name, cloud.model) == ("cloud", "big") and cloud.url.startswith("https://")
    monkeypatch.setenv("LLM_PROVIDER", "local")
    local = provider_from_settings(llm_settings())
    assert (local.name, local.model) == ("local", "small")
    assert local.url == "http://host.docker.internal:11434/v1/chat/completions"
    assert "Authorization" not in local.headers, "the paid key must never reach another server"
    assert local.max_context_chars < cloud.max_context_chars


def test_redaction_removes_common_secret_shapes():
    text = redact("password=hunter2 ghp_" + "a" * 30 + " sk-" + "b" * 30 + " AKIAABCDEFGHIJKLMNOP")
    assert "hunter2" not in text and "ghp_" not in text and "sk-" not in text and "AKIA" not in text


def test_ids_resolve_to_names_and_anything_unknown_rejects_the_output():
    ctx = context()
    good = validate_output(
        hypothesis(affectedSymbols=["S2", "S2"], suggestedTests=["T1"], hypothesis="S1 breaks S2; S9, T1"),
        ctx,
    )
    assert good[0]["hypothesis"] == "A#a breaks B#b; S9, ATest#t"
    assert good[0]["affectedSymbols"] == [B] and good[0]["suggestedTests"] == [T]
    assert validate_output(hypothesis(affectedSymbols=["p.Made#up()"]), ctx) is None
    assert validate_output(hypothesis(suggestedTests=["p.MadeUpTest#t()"]), ctx) is None
    assert validate_output(hypothesis(supportingRefs=[]), ctx) is None
    assert validate_output({"hypotheses": [{"title": "x"}]}, ctx) is None
    # Without related tests the schema still has a legal value, and it never reaches the report.
    assert validate_output(hypothesis(suggestedTests=["NONE"]), context(()))[0]["suggestedTests"] == []


def test_context_holds_names_and_signatures_but_never_source_bodies():
    ctx = context()
    assert set(ctx) == {"symbols", "changedSymbols", "impactPaths", "staticFindings", "relatedTests"}
    assert ctx["symbols"] == {"S1": A, "S2": B} and ctx["impactPaths"] == [["S1", "S2"]]
    assert ctx["changedSymbols"] == [{"id": "S1", "changeType": "MODIFY"}]
    changed = build_context([change(new="int a()")], [], [], [])[0]["changedSymbols"][0]
    assert (changed["oldSignature"], changed["newSignature"]) == ("void a()", "int a()")


def test_context_is_shortened_to_the_budget_and_says_so():
    changes = [change(f"com.acme.Service{i}#handle(com.acme.Order)") for i in range(30)]
    paths = [[c.key, f"com.acme.Caller{i}#call()"] for i, c in enumerate(changes)]
    tests = [f"com.acme.Service{i}Test#works()" for i in range(30)]
    ctx, shortened = build_context(changes, paths, [{"title": "x"}], tests, 2000)
    assert shortened and len(json.dumps(ctx)) <= 2000
    assert ctx["changedSymbols"] and ctx["impactPaths"] and ctx["relatedTests"]
    assert build_context(changes[:3], paths[:3], [], tests[:3], 2000)[1] is False
    tiny, shortened = build_context(changes, paths, [{"title": "x" * 300}], tests, 10)
    assert shortened and len(tiny["changedSymbols"]) == 1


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
    result = analyze(FakeProvider(hypothesis(affectedSymbols=["S99"])))
    assert not [f for f in result["findings"] if f["source"] == "LLM"]
    assert result["llmInvocations"][0]["status"] == "REJECTED_OUTPUT"
    assert "LLM_REJECTED_OUTPUT_INVALID_OUTPUT" in result["warnings"]
    assert result["risk"] is not None


SETTINGS = LlmSettings(
    enabled=True,
    provider="cloud",
    model="test-model",
    base_url="https://llm.example.test/v1",
    api_key="test-key",
    input_usd_per_mtok=4.0,
    output_usd_per_mtok=20.0,
)
LOCAL = LlmSettings(enabled=True, provider="local", model="m", base_url="http://127.0.0.1:11434/v1")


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
    return ChatCompletionsProvider(settings, client=client), seen


def test_provider_requests_structured_output_and_parses_usage():
    llm, seen = provider(lambda r: httpx.Response(200, json=completion('{"hypotheses": []}')))
    result = llm.explain(context())
    assert result.status == "SUCCEEDED" and result.output == {"hypotheses": []}
    assert result.model_id == "test-model-2026" and result.provider == "cloud"
    assert result.estimated_cost_usd == estimate_cost(1000, 200, 4.0, 20.0) == 0.008
    request = seen["request"]
    assert str(request.url) == "https://llm.example.test/v1/chat/completions"
    assert request.headers["Authorization"] == "Bearer test-key"
    body = json.loads(request.content)
    assert body["model"] == "test-model" and body["response_format"]["type"] == "json_schema"
    schema = body["response_format"]["json_schema"]["schema"]
    assert "maxItems" not in str(schema) and "maxLength" not in str(schema)
    item = schema["properties"]["hypotheses"]["items"]
    assert item["additionalProperties"] is False
    assert item["properties"]["supportingRefs"]["items"]["enum"] == ["S1", "S2"]
    # Reasoning models reject the older parameter and a custom temperature.
    assert body["max_completion_tokens"] and "max_tokens" not in body and "temperature" not in body


def test_local_request_keeps_limits_and_sends_no_key():
    llm, seen = provider(lambda r: httpx.Response(200, json=completion('{"hypotheses": []}')), LOCAL)
    assert llm.explain(context()).provider == "local"
    body = json.loads(seen["request"].content)
    schema = body["response_format"]["json_schema"]["schema"]["properties"]["hypotheses"]
    assert schema["maxItems"] == 5 and schema["items"]["properties"]["suggestedTests"]["maxItems"] == 3
    assert body["max_tokens"] and body["temperature"] == 0
    assert "Authorization" not in seen["request"].headers


def test_cost_is_unknown_without_operator_prices():
    llm, _ = provider(lambda r: httpx.Response(200, json=completion('{"hypotheses": []}')), LOCAL)
    assert llm.explain(context()).estimated_cost_usd is None


def test_refusal_truncation_errors_and_bad_json_fail_closed_with_a_code():
    cases = [
        (lambda r: httpx.Response(200, json=completion("{}", refusal="no")), "FAILED", "REFUSED"),
        (lambda r: httpx.Response(200, json=completion("{}", finish="length")), "FAILED", "TRUNCATED"),
        (lambda r: httpx.Response(401, json={"error": "secret"}), "FAILED", "HTTP_401"),
        (lambda r: httpx.Response(302, headers={"Location": "https://else.test/"}), "FAILED", "HTTP_302"),
        (lambda r: httpx.Response(200, text="not json"), "FAILED", "INVALID_RESPONSE"),
        (lambda r: httpx.Response(200, json=[]), "FAILED", "INVALID_RESPONSE"),
        (lambda r: httpx.Response(200, json=completion("not json")), "REJECTED_OUTPUT", "INVALID_OUTPUT"),
        (
            lambda r: httpx.Response(200, json=completion([{"text": "{}"}])),
            "REJECTED_OUTPUT",
            "INVALID_OUTPUT",
        ),
    ]
    for handler, status, code in cases:
        llm, _ = provider(handler)
        result = llm.explain(context())
        assert (result.status, result.error_code) == (status, code)

    def raising(error):
        def handler(request):
            raise error("down", request=request)

        return handler

    for error, code in ((httpx.ConnectError, "UNREACHABLE"), (httpx.ReadTimeout, "TIMEOUT")):
        llm, _ = provider(raising(error))
        assert llm.explain(context()).error_code == code


def test_failure_code_is_visible_in_the_report():
    llm, _ = provider(lambda r: httpx.Response(401, json={}))
    result = analyze(llm)
    assert "LLM_FAILED_HTTP_401" in result["warnings"] and result["risk"] is not None


def test_plain_http_is_only_for_a_local_model_server():
    assert validate_base_url("https://llm.example.test/v1/") == "https://llm.example.test/v1"
    for url in ("http://127.0.0.1:11434/v1", "http://localhost:1/v1", "http://host.docker.internal:1/v1"):
        assert validate_base_url(url, "local") == url
        with pytest.raises(ValueError):
            validate_base_url(url, "cloud")
    bad = ["http://llm.example.test/v1", "ftp://x.test", "https://u:p@x.test", "https://x.test?k=1", ""]
    for url in bad:
        for name in ("cloud", "local"):
            with pytest.raises(ValueError):
                validate_base_url(url, name)


def test_model_and_cloud_key_are_required():
    for settings in (
        LlmSettings(enabled=True, provider="local", base_url="https://x.test"),
        LlmSettings(enabled=True, provider="cloud", base_url="https://x.test", model="m"),
    ):
        with pytest.raises(ValueError):
            ChatCompletionsProvider(settings)


def test_check_command_reports_state_without_calling_when_off(monkeypatch, capsys):
    monkeypatch.setenv("LLM_ENABLED", "false")
    assert check.main() == 2 and "LLM is off" in capsys.readouterr().out
    monkeypatch.setenv("LLM_ENABLED", "true")
    monkeypatch.setenv("LLM_PROVIDER", "cloud")
    monkeypatch.setenv("LLM_CLOUD_MODEL", "")
    assert check.main() == 2 and "LLM_CLOUD_MODEL" in capsys.readouterr().out
    monkeypatch.setenv("LLM_PROVIDER", "fake")
    assert check.main() == 0 and "SUCCEEDED" in capsys.readouterr().out


def test_excluded_paths_are_repository_relative():
    assert excluded_paths(" benchmark/, docs/samples ") == ("benchmark", "docs/samples")
    assert excluded_paths("") == ()
    for bad in ("../x", "a//b", "./a", "a\\b"):
        with pytest.raises(ValueError):
            excluded_paths(bad)
