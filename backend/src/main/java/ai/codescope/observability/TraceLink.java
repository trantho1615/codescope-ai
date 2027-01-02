package ai.codescope.observability;

import io.micrometer.tracing.Span;
import io.micrometer.tracing.Tracer;
import io.micrometer.tracing.propagation.Propagator;
import java.util.HashMap;
import java.util.Map;
import org.springframework.beans.factory.ObjectProvider;
import org.springframework.stereotype.Component;

/**
 * Carries a trace across the outbox, where the request that caused an event has already finished (ADR 0011).
 * Spans hold ids and outcomes only: never payloads, tokens or exception messages.
 */
@Component
public class TraceLink {
    private static final String TRACEPARENT = "traceparent";
    private final ObjectProvider<Tracer> tracer;
    private final ObjectProvider<Propagator> propagator;

    public TraceLink(ObjectProvider<Tracer> tracer, ObjectProvider<Propagator> propagator) {
        this.tracer = tracer; this.propagator = propagator;
    }

    /** W3C traceparent of the current span, or null outside a trace. */
    public String current() {
        Tracer active = tracer.getIfAvailable();
        Propagator codec = propagator.getIfAvailable();
        Span span = active == null || codec == null ? null : active.currentSpan();
        if (span == null) return null;
        Map<String, String> carrier = new HashMap<>();
        codec.inject(span.context(), carrier, Map::put);
        return carrier.get(TRACEPARENT);
    }

    /** Runs {@code body} in a span that continues {@code traceparent}, or starts a trace when it is null. */
    public void continueTrace(String traceparent, String name, Span.Kind kind, Map<String, String> tags, Body body)
            throws Exception {
        Tracer active = tracer.getIfAvailable();
        Propagator codec = propagator.getIfAvailable();
        if (active == null || codec == null) {
            body.run();
            return;
        }
        Map<String, String> carrier = traceparent == null ? Map.of() : Map.of(TRACEPARENT, traceparent);
        Span.Builder builder = codec.extract(carrier, Map::get).name(name).kind(kind);
        tags.forEach(builder::tag);
        Span span = builder.start();
        try (var scope = active.withSpan(span)) {
            body.run();
        } catch (Exception e) {
            span.tag("error.type", e.getClass().getSimpleName());
            throw e;
        } finally {
            span.end();
        }
    }

    @FunctionalInterface
    public interface Body { void run() throws Exception; }
}
