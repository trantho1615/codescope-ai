package ai.codescope.observability;

import io.micrometer.observation.ObservationPredicate;
import io.opentelemetry.exporter.otlp.http.trace.OtlpHttpSpanExporter;
import io.opentelemetry.sdk.trace.export.SpanExporter;
import java.time.Duration;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.boot.autoconfigure.condition.ConditionalOnExpression;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.http.server.observation.ServerRequestObservationContext;

@Configuration(proxyBeanMethods = false)
class TracingConfig {
    /** Exported only when an endpoint is set; compose passes an unset variable as an empty string. */
    @Bean
    @ConditionalOnExpression("!'${codescope.otlp-traces-endpoint:}'.isBlank()")
    SpanExporter spanExporter(@Value("${codescope.otlp-traces-endpoint}") String endpoint) {
        return new RedactingSpanExporter(
                OtlpHttpSpanExporter.builder().setEndpoint(endpoint).setTimeout(Duration.ofSeconds(5)).build());
    }

    /** Probes and scrapes every few seconds, and the one-second outbox poll, would bury the real traces. */
    @Bean
    ObservationPredicate ignoreBackgroundNoise() {
        return (name, context) -> !name.startsWith("tasks.scheduled")
                && !(context instanceof ServerRequestObservationContext http && http.getCarrier() != null
                        && http.getCarrier().getRequestURI().startsWith("/actuator"));
    }
}
