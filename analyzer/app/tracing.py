"""Worker side of the distributed trace (ADR 0011). Without OTLP_TRACES_ENDPOINT every call is a no-op.

Spans hold ids, counts and stable codes only: never payloads, tokens, source or exception messages.
The trace context is sent to our own backend only, never to GitHub or to a model provider.
"""

import os
from collections.abc import Iterator, Mapping
from contextlib import contextmanager

from opentelemetry import trace
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from opentelemetry.trace import Span, SpanKind, Status, StatusCode
from opentelemetry.trace.propagation.tracecontext import TraceContextTextMapPropagator

CONSUMER, CLIENT = SpanKind.CONSUMER, SpanKind.CLIENT
_W3C = TraceContextTextMapPropagator()


def configure() -> bool:
    endpoint = os.environ.get("OTLP_TRACES_ENDPOINT", "").strip()
    if not endpoint:
        return False
    resource = Resource.create(
        {
            "service.name": "codescope-worker",
            "service.version": os.environ.get("APP_VERSION", "dev"),
            "deployment.environment.name": os.environ.get("DEPLOY_ENVIRONMENT") or "local",
        }
    )
    provider = TracerProvider(resource=resource)
    # Batches in a background thread; if the trace store is down, spans are dropped and analysis goes on.
    provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter(endpoint=endpoint, timeout=5)))
    trace.set_tracer_provider(provider)
    return True


@contextmanager
def span(
    name: str, *, kind: SpanKind = SpanKind.INTERNAL, parent: Mapping | None = None, **attributes
) -> Iterator[Span]:
    """Current-span context; ``parent`` is a carrier holding a W3C traceparent, e.g. AMQP headers."""
    carrier = {"traceparent": str(parent["traceparent"])} if parent and "traceparent" in parent else {}
    with trace.get_tracer("codescope.worker").start_as_current_span(
        name,
        context=_W3C.extract(carrier) if carrier else None,
        kind=kind,
        attributes={f"codescope.{k}": v for k, v in attributes.items() if v is not None},
        record_exception=False,  # exception text may echo repository content
        set_status_on_exception=False,
    ) as current:
        try:
            yield current
        except Exception as error:
            fail(current, type(error).__name__)
            raise


def fail(current: Span, code: str) -> None:
    current.set_attribute("error.type", code)
    current.set_status(Status(StatusCode.ERROR))


def headers() -> dict[str, str]:
    """traceparent of the current span for a call to our own backend; empty when tracing is off."""
    carrier: dict[str, str] = {}
    _W3C.inject(carrier)
    return carrier


def trace_id() -> str:
    context = trace.get_current_span().get_span_context()
    return trace.format_trace_id(context.trace_id) if context.is_valid else "-"
