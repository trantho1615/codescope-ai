package ai.codescope.analysis;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.doNothing;
import static org.mockito.Mockito.doThrow;

import ai.codescope.IntegrationBase;
import ai.codescope.github.CheckRunPublisher;
import ai.codescope.github.GitHubAppClient;
import ai.codescope.outbox.OutboxPublisher;
import java.security.KeyPairGenerator;
import java.util.Base64;
import java.util.UUID;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.test.context.DynamicPropertyRegistry;
import org.springframework.test.context.DynamicPropertySource;
import org.springframework.test.context.TestPropertySource;
import org.springframework.test.context.bean.override.mockito.MockitoBean;

/** Check Runs switched on, with GitHub's answer under the control of the test. */
@TestPropertySource(properties = "codescope.checks-enabled=true")
class CheckRunOutboxIT extends IntegrationBase {
    @MockitoBean private CheckRunPublisher checks;
    @Autowired private OutboxPublisher outbox;

    /** Check Runs need configured credentials at startup. This key exists for the test run only. */
    @DynamicPropertySource
    static void credentials(DynamicPropertyRegistry registry) throws Exception {
        var generator = KeyPairGenerator.getInstance("RSA");
        generator.initialize(2048);
        String key = Base64.getEncoder().encodeToString(generator.generateKeyPair().getPrivate().getEncoded());
        registry.add("codescope.github.app-id", () -> "1");
        registry.add("codescope.github.private-key", () -> "-----BEGIN PRIVATE KEY-----" + key + "-----END PRIVATE KEY-----");
    }

    private void fail(UUID run) throws Exception {
        String event = db.queryForObject("SELECT current_event_id::text FROM analysis_runs WHERE id=?", String.class, run);
        assertEquals(200, api("POST", "/internal/v1/analyses/" + run + "/start", access.workerToken(),
                "{\"schemaVersion\":1,\"eventId\":\"" + event + "\"}").statusCode());
        var stored = api("POST", "/internal/v1/analyses/" + run + "/result", access.workerToken(), """
                {"schemaVersion":1,"eventId":"%s","status":"FAILED","errorCode":"INDEXER_TIMEOUT",
                "analysisVersion":"x","risk":null,"summary":{"changedSymbols":0,"potentiallyImpactedSymbols":0,
                "impactedEntrypoints":0,"relatedTests":0,"unresolvedReferences":0,"unparsedFiles":0,"truncated":false,
                "durationMs":0},"changes":[],"nodes":[],"edges":[],"findings":[],"tests":[],"llmInvocations":[],
                "warnings":[]}""".formatted(event));
        assertEquals(204, stored.statusCode(), stored.body());
    }

    private int pendingChecks() {
        return db.queryForObject("SELECT count(*) FROM outbox_events WHERE event_type='CheckRunRequestedV1'"
                + " AND published_at IS NULL", Integer.class);
    }

    @Test void retryIsStoredWhileTheFirstCheckRunIsStillWaiting() throws Exception {
        UUID run = webhook(null);
        fail(run);
        UUID pr = db.queryForObject("SELECT id FROM pull_requests", UUID.class);
        assertEquals(202, api("POST", "/api/v1/pulls/" + pr + "/analyses", access.apiToken(), "").statusCode());
        fail(run);
        assertEquals(1, pendingChecks(), "the publisher reads the current state, so one pending request is enough");
    }

    @Test void checkRunThatGitHubWillNeverAcceptIsGivenUp() throws Exception {
        UUID run = webhook(null);
        fail(run);
        db.update("UPDATE outbox_events SET published_at=now() WHERE event_type='AnalysisRequestedV2'");
        doThrow(new GitHubAppClient.GitHubException(422)).when(checks).publish(any());
        for (int attempt = 0; attempt < OutboxPublisher.MAX_REFUSALS; attempt++) {
            assertEquals(1, pendingChecks());
            db.update("UPDATE outbox_events SET next_attempt_at=now()");
            assertFalse(outbox.publishOne());
        }
        assertEquals(0, pendingChecks());
        assertEquals("GAVE_UP_HTTP_422", db.queryForObject(
                "SELECT last_error FROM outbox_events WHERE event_type='CheckRunRequestedV1'", String.class));
    }

    @Test void outagesAreRetriedForeverAndDoNotBlockOtherEvents() throws Exception {
        UUID run = webhook(null);
        fail(run);
        db.update("UPDATE outbox_events SET published_at=now() WHERE event_type='AnalysisRequestedV2'");
        doThrow(new GitHubAppClient.GitHubException(503)).when(checks).publish(run);
        db.update("UPDATE outbox_events SET attempts=50 WHERE published_at IS NULL");
        assertFalse(outbox.publishOne());
        assertEquals(1, pendingChecks());
        UUID other = webhook("c".repeat(40));
        fail(other);
        db.update("UPDATE outbox_events SET published_at=now() WHERE event_type='AnalysisRequestedV2'");
        doNothing().when(checks).publish(other);
        db.update("UPDATE outbox_events SET next_attempt_at=now() - interval '1 second' WHERE aggregate_id=?", run);
        db.update("UPDATE outbox_events SET next_attempt_at=now() - interval '1 minute' WHERE aggregate_id=?", other);
        assertTrue(outbox.publishOne(), "the event that has waited longest since it became due goes first");
    }
}
