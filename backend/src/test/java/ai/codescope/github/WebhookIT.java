package ai.codescope.github;

import static org.junit.jupiter.api.Assertions.*;

import ai.codescope.IntegrationBase;
import ai.codescope.observability.TraceLink;
import ai.codescope.outbox.OutboxPublisher;
import ai.codescope.outbox.RabbitTransport;
import com.rabbitmq.client.ConnectionFactory;
import io.micrometer.core.instrument.simple.SimpleMeterRegistry;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.UUID;
import java.util.concurrent.Executors;
import org.flywaydb.core.Flyway;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.transaction.support.TransactionTemplate;

class WebhookIT extends IntegrationBase {
    @Autowired Flyway flyway;
    @Autowired OutboxPublisher publisher;
    @Autowired TransactionTemplate transactions;
    @Autowired CheckRunPublisher checks;
    @Autowired TraceLink traces;

    @Test void validDeliveryAndEquivalentEventCreateOneRun() throws Exception {
        String delivery = UUID.randomUUID().toString();
        assertEquals(202, send(fixture, delivery, sign(fixture), "pull_request").statusCode());
        var duplicate = send(fixture, delivery, sign(fixture), "pull_request");
        assertEquals("DUPLICATE_DELIVERY", json.readTree(duplicate.body()).path("outcome").asString());
        var equivalent = send(fixture, UUID.randomUUID().toString(), sign(fixture), "pull_request");
        assertEquals("EXISTING_RUN", json.readTree(equivalent.body()).path("outcome").asString());
        assertEquals(2, count("webhook_deliveries"));
        assertEquals(1, count("analysis_runs"));
        assertEquals(1, count("outbox_events"));
        assertEquals("STATIC", db.queryForObject("SELECT execution_mode FROM analysis_runs", String.class));
        assertEquals(db.queryForObject("SELECT id FROM analysis_runs", UUID.class),
                db.queryForObject("SELECT latest_run_id FROM pull_requests", UUID.class));
        assertEquals(1, count("run_transitions"));
        assertEquals(0, flyway.migrate().migrationsExecuted);
        assertThrows(org.springframework.dao.DataIntegrityViolationException.class, () -> db.execute("""
                INSERT INTO analysis_runs(id, pull_request_id, base_sha, head_sha, analyzer_config_hash, status,
                execution_mode, scoring_version) SELECT gen_random_uuid(), pull_request_id, base_sha, head_sha,
                analyzer_config_hash, status, execution_mode, scoring_version FROM analysis_runs"""));
    }

    @Test void concurrentEquivalentDeliveriesAreIdempotent() throws Exception {
        try (var pool = Executors.newFixedThreadPool(4)) {
            var requests = java.util.stream.IntStream.range(0, 4).mapToObj(i -> pool.submit(() ->
                    send(fixture, UUID.randomUUID().toString(), sign(fixture), "pull_request").statusCode())).toList();
            for (var result : requests) assertEquals(202, result.get());
        }
        assertEquals(1, count("analysis_runs"));
        assertEquals(1, count("outbox_events"));
    }

    @Test void newHeadSupersedesActiveRunAndBecomesLatest() throws Exception {
        UUID first = webhook(null);
        UUID second = webhook("c".repeat(40));
        assertEquals("SUPERSEDED", db.queryForObject("SELECT status FROM analysis_runs WHERE id=?", String.class, first));
        assertEquals("QUEUED", db.queryForObject("SELECT status FROM analysis_runs WHERE id=?", String.class, second));
        assertEquals("c".repeat(40), db.queryForObject("SELECT latest_head_sha FROM pull_requests", String.class));
        assertEquals(second, db.queryForObject("SELECT latest_run_id FROM pull_requests", UUID.class));
    }

    @Test void invalidMissingAndTamperedSignaturesDoNotWrite() throws Exception {
        var missing = send(fixture, UUID.randomUUID().toString(), null, "pull_request");
        assertEquals(401, missing.statusCode());
        assertEquals("INVALID_SIGNATURE", json.readTree(missing.body()).path("code").asString());
        assertEquals(missing.headers().firstValue("X-Correlation-ID").orElseThrow(),
                json.readTree(missing.body()).path("correlationId").asString());
        assertEquals(401, send(fixture, UUID.randomUUID().toString(), "sha256=" + "0".repeat(64), "pull_request").statusCode());
        byte[] changed = (new String(fixture, StandardCharsets.UTF_8) + " ").getBytes(StandardCharsets.UTF_8);
        assertEquals(401, send(changed, UUID.randomUUID().toString(), sign(fixture), "pull_request").statusCode());
        assertEquals(0, count("webhook_deliveries"));
    }

    @Test void unauthorizedRepositoryAndMalformedPayloadDoNotWrite() throws Exception {
        byte[] other = new String(fixture, StandardCharsets.UTF_8).replace("2001", "9999").getBytes(StandardCharsets.UTF_8);
        assertEquals(403, send(other, UUID.randomUUID().toString(), sign(other), "pull_request").statusCode());
        byte[] invalid = "{".getBytes(StandardCharsets.UTF_8);
        assertEquals(400, send(invalid, UUID.randomUUID().toString(), sign(invalid), "pull_request").statusCode());
        assertEquals(400, send(fixture, "not-a-uuid", sign(fixture), "pull_request").statusCode());
        assertEquals(0, count("analysis_runs"));
    }

    @Test void unsupportedSignedEventsAndActionsAreIgnored() throws Exception {
        assertEquals(204, send(fixture, UUID.randomUUID().toString(), sign(fixture), "issues").statusCode());
        byte[] closed = new String(fixture, StandardCharsets.UTF_8).replace("opened", "closed").getBytes(StandardCharsets.UTF_8);
        assertEquals(204, send(closed, UUID.randomUUID().toString(), sign(closed), "pull_request").statusCode());
        assertEquals(0, count("webhook_deliveries"));
    }

    @Test void oversizedPayloadIsBounded() throws Exception {
        byte[] huge = new byte[1_048_577];
        assertEquals(413, send(huge, UUID.randomUUID().toString(), sign(huge), "pull_request").statusCode());
        assertEquals(0, count("analysis_runs"));
    }

    @Test void outboxFailureRollsBackEntireIngress() throws Exception {
        db.execute("ALTER TABLE outbox_events ADD CONSTRAINT integration_force_failure CHECK (false) NOT VALID");
        try {
            assertEquals(500, send(fixture, UUID.randomUUID().toString(), sign(fixture), "pull_request").statusCode());
            for (String table : TABLES) assertEquals(0, count(table), table);
        } finally {
            db.execute("ALTER TABLE outbox_events DROP CONSTRAINT integration_force_failure");
        }
    }

    @Test void unavailableBrokerRetainsOutboxThenRecoveryPublishesPersistentContract() throws Exception {
        webhook(null);
        var unavailable = new RabbitTransport("127.0.0.1", 1, "codescope", "not-used", "codescope-it", traces);
        assertFalse(new OutboxPublisher(db, transactions, unavailable, checks, new SimpleMeterRegistry(), traces, false).publishOne());
        assertEquals(1, db.queryForObject(
                "SELECT count(*) FROM outbox_events WHERE published_at IS NULL AND attempts=1 AND last_error IS NOT NULL", Integer.class));
        db.update("UPDATE outbox_events SET next_attempt_at=now()");
        ConnectionFactory broker = new ConnectionFactory();
        broker.setHost(System.getenv().getOrDefault("RABBITMQ_HOST", "localhost"));
        broker.setUsername("codescope");
        broker.setPassword(System.getenv("RABBITMQ_PASSWORD"));
        broker.setVirtualHost("codescope-it");
        try (var connection = broker.newConnection(); var channel = connection.createChannel()) {
            RabbitTransport.declareTopology(channel);
            channel.queuePurge(RabbitTransport.QUEUE);
            assertTrue(publisher.publishOne());
            assertFalse(publisher.publishOne());
            var message = channel.basicGet(RabbitTransport.QUEUE, false);
            assertNotNull(message);
            assertEquals(2, message.getProps().getDeliveryMode());
            assertEquals("AnalysisRequestedV2", message.getProps().getType());
            // The worker continues the trace of the webhook request, not one started by the relay.
            String stored = db.queryForObject("SELECT traceparent FROM outbox_events", String.class);
            assertTrue(stored.matches("00-[0-9a-f]{32}-[0-9a-f]{16}-0[13]"), stored);
            String sent = message.getProps().getHeaders().get("traceparent").toString();
            assertEquals(stored.substring(0, 35), sent.substring(0, 35));
            assertNotEquals(stored, sent);
            var event = json.readTree(message.getBody());
            assertEquals(2, event.path("schemaVersion").asInt());
            assertEquals("codescope-fixtures/sample", event.path("repositoryFullName").asString());
            assertEquals(db.queryForObject("SELECT id::text FROM outbox_events", String.class), event.path("eventId").asString());
            assertEquals(db.queryForObject("SELECT current_event_id::text FROM analysis_runs", String.class),
                    event.path("eventId").asString());
            // Shared with the Python contract test (CONTRACT_INTEGRATION=true).
            Path generated = Path.of("target/contract-samples/analysis-requested-v2.json");
            Files.createDirectories(generated.getParent());
            Files.write(generated, message.getBody());
            channel.basicAck(message.getEnvelope().getDeliveryTag(), false);
        }
        assertEquals(1, db.queryForObject(
                "SELECT count(*) FROM outbox_events WHERE published_at IS NOT NULL AND attempts=2 AND last_error IS NULL", Integer.class));
    }
}
