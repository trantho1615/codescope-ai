package ai.codescope.outbox;

import ai.codescope.github.CheckRunPublisher;
import ai.codescope.github.GitHubAppClient;
import ai.codescope.observability.TraceLink;
import io.micrometer.core.instrument.Gauge;
import io.micrometer.core.instrument.MeterRegistry;
import io.micrometer.tracing.Span;
import java.util.Map;
import java.util.Set;
import java.util.UUID;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Component;
import org.springframework.transaction.support.TransactionTemplate;

/**
 * Transactional outbox relay. One row per tick under FOR UPDATE SKIP LOCKED (safe with several backend
 * instances); failures back off exponentially (capped at 5 min). A check run that GitHub keeps refusing as
 * invalid is given up after a while; everything else is retried until it succeeds. Analysis requests go to RabbitMQ with
 * publisher confirms; check-run requests go to GitHub. Delivery is at-least-once.
 */
@Component
public class OutboxPublisher {
    private static final Logger LOG = LoggerFactory.getLogger(OutboxPublisher.class);
    /** Refusals that no retry or operator can fix. 401, 403 and 429 are not: credentials, permissions, rate limit. */
    private static final Set<Integer> PERMANENT = Set.of(400, 404, 410, 422);
    public static final int MAX_REFUSALS = 10;
    private final JdbcTemplate db;
    private final TransactionTemplate transaction;
    private final EventTransport transport;
    private final CheckRunPublisher checks;
    private final MeterRegistry meters;
    private final boolean enabled;
    private final TraceLink traces;

    public OutboxPublisher(JdbcTemplate db, TransactionTemplate transaction, EventTransport transport,
                           CheckRunPublisher checks, MeterRegistry meters, TraceLink traces,
                           @Value("${codescope.outbox-enabled}") boolean enabled) {
        this.db = db; this.transaction = transaction; this.transport = transport; this.checks = checks;
        this.meters = meters; this.enabled = enabled; this.traces = traces;
        Gauge.builder("codescope.outbox.pending", () -> pendingCount()).register(meters);
    }

    private double pendingCount() {
        try {
            Long pending = db.queryForObject("SELECT count(*) FROM outbox_events WHERE published_at IS NULL", Long.class);
            return pending == null ? 0 : pending;
        } catch (RuntimeException e) {
            return Double.NaN;
        }
    }

    @Scheduled(fixedDelayString = "${codescope.outbox-delay-ms}")
    public void tick() {
        if (!enabled) return;
        try {
            // Drain a small burst per tick so a backlog clears without starving other work.
            for (int i = 0; i < 20 && publishOne(); i++) { /* continue draining */ }
        } catch (RuntimeException e) {
            LOG.warn("outbox_transaction_failed errorType={}", e.getClass().getSimpleName());
        }
    }

    public boolean publishOne() {
        return Boolean.TRUE.equals(transaction.execute(status -> {
            var events = db.query("""
                    SELECT id, event_type, aggregate_id, payload::text, attempts, payload->>'correlationId', traceparent FROM outbox_events
                    WHERE published_at IS NULL AND next_attempt_at <= now()
                    ORDER BY next_attempt_at, created_at LIMIT 1 FOR UPDATE SKIP LOCKED
                    """, (rs, row) -> new Pending(rs.getObject(1, UUID.class), rs.getString(2), rs.getObject(3, UUID.class),
                    rs.getString(4), rs.getInt(5), rs.getString(6), rs.getString(7)));
            if (events.isEmpty()) return false;
            Pending event = events.getFirst();
            try {
                boolean check = event.type().equals("CheckRunRequestedV1");
                traces.continueTrace(event.traceparent(), check ? "publish check run" : "publish analysis request",
                        check ? Span.Kind.CLIENT : Span.Kind.PRODUCER,
                        Map.of("codescope.run_id", event.aggregate().toString(), "codescope.event_type", event.type(),
                                "codescope.publish_attempt", String.valueOf(event.attempts() + 1)), () -> {
                            if (check) checks.publish(event.aggregate());
                            else transport.publish(event.id(), event.type(), event.payload());
                        });
            } catch (Exception e) {
                if (e instanceof GitHubAppClient.GitHubException refused && PERMANENT.contains(refused.status())
                        && event.attempts() + 1 >= MAX_REFUSALS) {
                    db.update("UPDATE outbox_events SET published_at=now(), attempts=attempts+1, last_error=? WHERE id=?",
                            "GAVE_UP_HTTP_" + refused.status(), event.id());
                    meters.counter("codescope.outbox.publish", "type", event.type(), "outcome", "abandoned").increment();
                    LOG.error("outbox_abandoned eventId={} type={} correlationId={} status={}", event.id(), event.type(),
                            event.correlationId(), refused.status());
                    return false;
                }
                long delaySeconds = Math.min(300, 1L << Math.min(event.attempts(), 8));
                db.update("""
                        UPDATE outbox_events SET attempts=attempts+1, last_error=?,
                        next_attempt_at=now() + (? * interval '1 second') WHERE id=?""",
                        e.getClass().getSimpleName(), delaySeconds, event.id());
                meters.counter("codescope.outbox.publish", "type", event.type(), "outcome", "deferred").increment();
                LOG.warn("outbox_publish_deferred eventId={} type={} correlationId={} errorType={}", event.id(),
                        event.type(), event.correlationId(), e.getClass().getSimpleName());
                return false;
            }
            db.update("UPDATE outbox_events SET published_at=now(), attempts=attempts+1, last_error=NULL WHERE id=?", event.id());
            meters.counter("codescope.outbox.publish", "type", event.type(), "outcome", "published").increment();
            LOG.info("outbox_published eventId={} type={} correlationId={}", event.id(), event.type(), event.correlationId());
            return true;
        }));
    }

    private record Pending(UUID id, String type, UUID aggregate, String payload, int attempts, String correlationId,
                           String traceparent) {}
}
