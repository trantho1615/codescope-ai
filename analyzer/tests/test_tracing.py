"""The worker continues the trace that started at the webhook and never puts content in spans."""

import json
import socket
from unittest.mock import Mock

import httpx
import pytest
from opentelemetry import trace
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from test_worker import START, event

from app import tracing
from app.pipeline import failed_result
from app.worker.main import Backend, process

TRACE = "4bf92f3577b34da6a3ce929d0e0e4736"
HEADERS = {"traceparent": f"00-{TRACE}-00f067aa0ba902b7-01"}


@pytest.fixture
def spans(monkeypatch):
    exporter = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    monkeypatch.setattr(trace, "get_tracer", provider.get_tracer)
    return lambda: {s.name: s for s in exporter.get_finished_spans()}


def run(payload, handler, analyze, headers=HEADERS):
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        backend = Backend(client, "http://backend.test", "w" * 24, sleep=Mock())
        return process(json.dumps(payload).encode(), backend, analyze, headers)


def ok(payload, seen=None):
    def handler(request):
        if seen is not None:
            seen.append(request.headers.get("traceparent"))
        if request.url.path.endswith("/start"):
            return httpx.Response(200, json={**START, "runId": payload["runId"]})
        return httpx.Response(204)

    return handler


def test_one_trace_from_the_queue_to_the_backend(spans):
    payload, seen = event(), []
    result = {**failed_result(payload["eventId"], "SOURCE_NOT_FOUND")}
    assert run(payload, ok(payload, seen), Mock(return_value=result)) == "ack"
    done = spans()
    assert set(done) == {"process analysis", "backend start", "backend result"}
    assert {trace.format_trace_id(s.context.trace_id) for s in done.values()} == {TRACE}
    root = done["process analysis"]
    assert trace.format_span_id(root.parent.span_id) == "00f067aa0ba902b7"
    assert root.attributes["codescope.run_id"] == payload["runId"]
    assert root.attributes["codescope.outcome"] == "FAILED"
    assert root.attributes["error.type"] == "SOURCE_NOT_FOUND"
    calls = [done["backend start"], done["backend result"]]
    assert seen == [f"00-{TRACE}-{trace.format_span_id(s.context.span_id)}-01" for s in calls]


@pytest.mark.parametrize("headers", [None, {}, {"traceparent": "garbage"}])
def test_missing_or_invalid_context_starts_a_new_trace(spans, headers):
    payload = event()
    analyze = Mock(return_value=failed_result(payload["eventId"], "X"))
    assert run(payload, ok(payload), analyze, headers) == "ack"
    assert spans()["process analysis"].parent is None


def test_exception_text_never_reaches_a_span(spans):
    payload = event()
    secret = "token=ghs_do_not_export"
    assert run(payload, ok(payload), Mock(side_effect=ValueError(secret))) == "dead-letter"
    root = spans()["process analysis"]
    assert root.attributes["error.type"] == "ValueError"
    assert root.attributes["codescope.outcome"] == "DEAD_LETTERED"
    with pytest.raises(RuntimeError), tracing.span("step"):
        raise RuntimeError(secret)
    assert all(secret not in s.to_json() for s in spans().values())


def test_off_without_an_endpoint(monkeypatch):
    monkeypatch.setenv("OTLP_TRACES_ENDPOINT", " ")
    assert tracing.configure() is False
    with tracing.span("step") as current:
        assert not current.is_recording()
        assert tracing.headers() == {} and tracing.trace_id() == "-"


def test_an_unreachable_trace_store_does_not_disturb_the_work(monkeypatch):
    with socket.socket() as free:
        free.bind(("127.0.0.1", 0))
        port = free.getsockname()[1]
    monkeypatch.setenv("OTLP_TRACES_ENDPOINT", f"http://127.0.0.1:{port}/v1/traces")
    installed = []
    monkeypatch.setattr(trace, "set_tracer_provider", installed.append)
    assert tracing.configure() is True
    monkeypatch.setattr(trace, "get_tracer", installed[0].get_tracer)
    with tracing.span("step") as current:
        assert current.is_recording()
    # Left to the daemon thread: dropping a batch must not raise into the analysis.
