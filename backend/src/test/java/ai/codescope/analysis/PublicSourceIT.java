package ai.codescope.analysis;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotEquals;

import ai.codescope.IntegrationBase;
import ai.codescope.api.ContractValidator;
import java.util.List;
import java.util.UUID;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.test.context.TestPropertySource;

/** SOURCE_MODE=github-public starts without GitHub App credentials and hands the worker no token. */
@TestPropertySource(properties = {"codescope.source-mode=github-public", "codescope.analysis-config-tag=llm=true/local/m"})
class PublicSourceIT extends IntegrationBase {
    @Autowired private ContractValidator contracts;

    @Test void workerGetsTheRepositoryNameButNoToken() throws Exception {
        UUID run = webhook(null);
        String event = db.queryForObject("SELECT current_event_id::text FROM analysis_runs WHERE id=?", String.class, run);
        var response = api("POST", "/internal/v1/analyses/" + run + "/start", access.workerToken(),
                "{\"schemaVersion\":1,\"eventId\":\"" + event + "\"}");
        assertEquals(200, response.statusCode(), response.body());
        var start = json.readTree(response.body());
        // The worker rejects anything outside this contract, so check the real response against it.
        assertEquals(List.of(), contracts.errors(ContractValidator.START, start));
        var source = start.path("source");
        assertEquals("github-public", source.path("kind").asString());
        assertFalse(source.path("fullName").asString().isBlank());
        assertFalse(source.has("token"));
    }

    @Test void operatorSettingsArePartOfTheRunIdentity() throws Exception {
        UUID run = webhook(null);
        assertEquals(run, webhook(null));
        String stored = db.queryForObject("SELECT analyzer_config_hash FROM analysis_runs WHERE id=?", String.class, run);
        assertEquals(AnalysisScheduler.configHash("llm=true/local/m"), stored);
        assertNotEquals(AnalysisScheduler.configHash(""), stored);
    }
}
