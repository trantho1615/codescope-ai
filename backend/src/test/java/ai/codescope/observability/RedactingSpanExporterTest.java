package ai.codescope.observability;

import static org.junit.jupiter.api.Assertions.*;

import io.opentelemetry.api.trace.StatusCode;
import io.opentelemetry.sdk.common.CompletableResultCode;
import io.opentelemetry.sdk.trace.SdkTracerProvider;
import io.opentelemetry.sdk.trace.data.SpanData;
import io.opentelemetry.sdk.trace.export.SimpleSpanProcessor;
import io.opentelemetry.sdk.trace.export.SpanExporter;
import java.util.ArrayList;
import java.util.Collection;
import java.util.List;
import org.junit.jupiter.api.Test;

class RedactingSpanExporterTest {
    private final List<SpanData> exported = new ArrayList<>();
    private final SpanExporter sink = new SpanExporter() {
        @Override public CompletableResultCode export(Collection<SpanData> spans) {
            exported.addAll(spans);
            return CompletableResultCode.ofSuccess();
        }
        @Override public CompletableResultCode flush() { return CompletableResultCode.ofSuccess(); }
        @Override public CompletableResultCode shutdown() { return CompletableResultCode.ofSuccess(); }
    };

    /** What Micrometer does for a failed observation: the message may echo SQL values or a payload. */
    @Test void exceptionTextIsNotExported() {
        try (var provider = SdkTracerProvider.builder()
                .addSpanProcessor(SimpleSpanProcessor.create(new RedactingSpanExporter(sink))).build()) {
            var span = provider.get("test").spanBuilder("http post /webhooks/github").startSpan();
            var error = new IllegalStateException("Detail: (secret-value)");
            span.setAttribute("exception", "IllegalStateException");
            span.addEvent("kept");
            span.recordException(error);
            span.setStatus(StatusCode.ERROR, error.getMessage());
            span.end();
        }
        SpanData data = exported.getFirst();
        assertEquals(List.of("kept"), data.getEvents().stream().map(event -> event.getName()).toList());
        assertEquals(StatusCode.ERROR, data.getStatus().getStatusCode());
        assertEquals("", data.getStatus().getDescription());
        assertEquals("http post /webhooks/github", data.getName());
        assertEquals(1, data.getAttributes().size());
    }
}
