import json
import os
from pathlib import Path
from unittest.mock import Mock
from uuid import uuid4

import httpx
import pytest
from jsonschema import ValidationError

from app.pipeline import failed_result
from app.worker.main import Backend, process, validate_event

ROOT = Path(__file__).resolve().parents[2]


def event(**overrides):
    payload = {
        "schemaVersion": 2,
        "eventType": "AnalysisRequestedV2",
        "eventId": str(uuid4()),
        "correlationId": str(uuid4()),
        "occurredAt": "2026-12-08T00:00:00Z",
        "runId": str(uuid4()),
        "repositoryId": str(uuid4()),
        "installationId": 1001,
        "githubRepositoryId": 2001,
        "repositoryFullName": "codescope-fixtures/sample",
        "prNumber": 7,
        "baseSha": "a" * 40,
        "headSha": "b" * 40,
        "analyzerConfigHash": "c" * 64,
        "attempt": 1,
    }
    payload.update(overrides)
    return payload


START = {"schemaVersion": 1, "runId": None, "status": "RUNNING", "source": {"kind": "fixture"}}


@pytest.mark.parametrize(
    "field,value",
    [
        ("schemaVersion", 1),
        ("eventType", "AnalysisRequestedV1"),
        ("headSha", "short"),
        ("runId", "not-a-uuid"),
        ("occurredAt", "yesterday"),
        ("repositoryFullName", "../x"),
        ("unknownField", "x"),
    ],
)
def test_rejects_invalid_or_unsupported_versions(field, value):
    with pytest.raises(ValidationError):
        validate_event(json.dumps(event(**{field: value})).encode())


def test_start_contract_needs_a_token_only_for_private_access():
    run, name = str(uuid4()), "acme/shop"
    sources = [
        ({"kind": "github-public", "fullName": name}, True),
        ({"kind": "github", "fullName": name, "token": "t" * 20}, True),
        ({"kind": "github", "fullName": name}, False),
        ({"kind": "github-public", "fullName": name, "token": "t" * 20}, False),
    ]
    for source, valid in sources:
        body = {**START, "runId": run, "source": source}
        transport = httpx.MockTransport(lambda r, body=body: httpx.Response(200, json=body))
        with httpx.Client(transport=transport) as client:
            backend = Backend(client, "http://backend.test", "w" * 24)
            if valid:
                assert backend.start(event(runId=run))["source"] == source
            else:
                with pytest.raises(ValidationError):
                    backend.start(event(runId=run))


def test_rejects_oversized_event():
    with pytest.raises(ValueError):
        validate_event(b" " * 16_385)


def backend_for(handler, sleep=None):
    client = httpx.Client(transport=httpx.MockTransport(handler))
    return Backend(client, "http://backend", "worker-token", sleep or Mock())


def test_claims_then_submits_result_with_identity_and_credentials():
    payload = event()
    calls = []

    def handler(request):
        calls.append(request.url.path.rsplit("/", 1)[-1])
        assert request.headers["Authorization"] == "Bearer worker-token"
        assert request.headers["X-Correlation-ID"] == payload["correlationId"]
        if request.url.path.endswith("/start"):
            assert json.loads(request.content) == {"schemaVersion": 1, "eventId": payload["eventId"]}
            return httpx.Response(200, json={**START, "runId": payload["runId"]})
        assert json.loads(request.content)["eventId"] == payload["eventId"]
        return httpx.Response(204)

    analyze = Mock(return_value=failed_result(payload["eventId"], "X"))
    assert process(json.dumps(payload).encode(), backend_for(handler), analyze) == "ack"
    assert calls == ["start", "result"]
    analyze.assert_called_once()


def test_superseded_or_finished_runs_are_acknowledged_without_analysis():
    analyze = Mock()
    backend = backend_for(lambda r: httpx.Response(409, json={"code": "RUN_SUPERSEDED"}))
    assert process(json.dumps(event()).encode(), backend, analyze) == "ack"
    analyze.assert_not_called()


@pytest.mark.parametrize("status,attempts", [(503, 3), (429, 3), (403, 1), (400, 1)])
def test_bounded_retry_then_dead_letter(status, attempts):
    handler = Mock(return_value=httpx.Response(status))
    sleep = Mock()
    assert process(json.dumps(event()).encode(), backend_for(handler, sleep), Mock()) == "dead-letter"
    assert handler.call_count == attempts
    assert sleep.call_count == attempts - 1


def test_transport_failure_is_bounded():
    handler = Mock(side_effect=httpx.ConnectError("down"))
    assert process(json.dumps(event()).encode(), backend_for(handler), Mock()) == "dead-letter"
    assert handler.call_count == 3


def test_invalid_start_response_is_dead_lettered():
    backend = backend_for(lambda r: httpx.Response(200, json={"status": "RUNNING"}))
    assert process(json.dumps(event()).encode(), backend, Mock()) == "dead-letter"


@pytest.mark.parametrize("bad_step", ["start", "result"])
def test_contract_error_marks_the_run_failed_instead_of_leaving_it_running(bad_step):
    payload, submitted = event(), []

    def handler(request):
        if request.url.path.endswith("/start"):
            body = {**START, "runId": payload["runId"]}
            return httpx.Response(200, json=body if bad_step == "result" else {"status": "RUNNING"})
        submitted.append(json.loads(request.content))
        return httpx.Response(400 if bad_step == "result" and len(submitted) == 1 else 204)

    analyze = Mock(return_value=failed_result(payload["eventId"], "X"))
    assert process(json.dumps(payload).encode(), backend_for(handler), analyze) == "dead-letter"
    assert submitted[-1]["status"] == "FAILED" and submitted[-1]["errorCode"] == "WORKER_CONTRACT_ERROR"


def test_run_fails_visibly_when_the_backend_cannot_get_a_github_token():
    """The backend claims the run before it asks GitHub, e.g. with a wrong App key."""
    payload, submitted = event(), []

    def handler(request):
        if request.url.path.endswith("/start"):
            return httpx.Response(503, json={"code": "GITHUB_UNAVAILABLE"})
        submitted.append(json.loads(request.content))
        return httpx.Response(204)

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        backend = Backend(client, "http://backend.test", "w" * 24, sleep=Mock())
        assert process(json.dumps(payload).encode(), backend, Mock()) == "dead-letter"
    assert [r["errorCode"] for r in submitted] == ["GITHUB_UNAVAILABLE"]


def test_poison_message_never_touches_network():
    handler = Mock()
    assert process(b"{", backend_for(handler), Mock()) == "dead-letter"
    handler.assert_not_called()


def test_java_generated_event_when_integration_requested():
    if os.environ.get("CONTRACT_INTEGRATION") != "true":
        pytest.skip("Set CONTRACT_INTEGRATION=true after mvn verify -Pintegration")
    generated = ROOT / "backend/target/contract-samples/analysis-requested-v2.json"
    validate_event(generated.read_bytes())
