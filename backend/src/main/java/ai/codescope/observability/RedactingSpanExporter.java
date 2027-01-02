package ai.codescope.observability;

import io.opentelemetry.sdk.common.CompletableResultCode;
import io.opentelemetry.sdk.trace.data.DelegatingSpanData;
import io.opentelemetry.sdk.trace.data.EventData;
import io.opentelemetry.sdk.trace.data.SpanData;
import io.opentelemetry.sdk.trace.data.StatusData;
import io.opentelemetry.sdk.trace.export.SpanExporter;
import java.util.Collection;
import java.util.List;

/** Drops exception messages and stack traces, which Micrometer records and which may echo payloads or SQL values. */
record RedactingSpanExporter(SpanExporter delegate) implements SpanExporter {
    @Override public CompletableResultCode export(Collection<SpanData> spans) {
        return delegate.export(spans.stream().<SpanData>map(Redacted::new).toList());
    }

    @Override public CompletableResultCode flush() { return delegate.flush(); }

    @Override public CompletableResultCode shutdown() { return delegate.shutdown(); }

    private static final class Redacted extends DelegatingSpanData {
        Redacted(SpanData span) { super(span); }

        @Override public List<EventData> getEvents() {
            return super.getEvents().stream().filter(event -> !event.getName().equals("exception")).toList();
        }

        @Override public StatusData getStatus() { return StatusData.create(super.getStatus().getStatusCode(), ""); }
    }
}
