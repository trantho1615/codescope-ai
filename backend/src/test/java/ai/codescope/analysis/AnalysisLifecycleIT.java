package ai.codescope.analysis;

import static org.junit.jupiter.api.Assertions.*;

import ai.codescope.IntegrationBase;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.UUID;
import org.junit.jupiter.api.Test;
import tools.jackson.databind.node.ObjectNode;

class AnalysisLifecycleIT extends IntegrationBase {

    private String eventOf(UUID run) {
        return db.queryForObject("SELECT current_event_id::text FROM analysis_runs WHERE id=?", String.class, run);
    }

    private ObjectNode result(UUID run) throws Exception {
        var node = (ObjectNode) json.readTree(Files.readString(Path.of("../contracts/examples/analysis-result-v1.json")));
        node.put("eventId", eventOf(run));
        return node;
    }

    private int start(UUID run, String eventId) throws Exception {
        return api("POST", "/internal/v1/analyses/" + run + "/start", access.workerToken(),
                "{\"schemaVersion\":1,\"eventId\":\"" + eventId + "\"}").statusCode();
    }

    private java.net.http.HttpResponse<String> submit(UUID run, Object body) throws Exception {
        return api("POST", "/internal/v1/analyses/" + run + "/result", access.workerToken(), json.writeValueAsString(body));
    }

    private String status(UUID run) {
        return db.queryForObject("SELECT status FROM analysis_runs WHERE id=?", String.class, run);
    }

    @Test void probesAreAnonymousButEverythingElseNeedsTheRightCredential() throws Exception {
        assertEquals(200, api("GET", "/actuator/health/readiness", null, null).statusCode());
        assertEquals(200, api("GET", "/actuator/health/liveness", null, null).statusCode());
        var metrics = api("GET", "/actuator/prometheus", null, null);
        assertEquals(200, metrics.statusCode());
        assertTrue(metrics.body().contains("codescope_outbox_pending"));
        assertFalse(api("GET", "/actuator/health", null, null).body().contains("components"));
        assertEquals(401, api("GET", "/actuator/info", null, null).statusCode());
        UUID run = webhook(null);
        assertEquals(401, api("GET", "/api/v1/analyses/" + run, access.workerToken(), null).statusCode());
        assertEquals(401, api("POST", "/internal/v1/analyses/" + run + "/start", access.apiToken(),
                "{\"schemaVersion\":1,\"eventId\":\"" + eventOf(run) + "\"}").statusCode());
    }

    @Test void fullLifecyclePersistsReportAndIsIdempotent() throws Exception {
        UUID run = webhook(null);
        var started = api("POST", "/internal/v1/analyses/" + run + "/start", access.workerToken(),
                "{\"schemaVersion\":1,\"eventId\":\"" + eventOf(run) + "\"}");
        assertEquals(200, started.statusCode());
        assertEquals("fixture", json.readTree(started.body()).path("source").path("kind").asString());
        assertEquals("RUNNING", status(run));
        assertEquals(200, start(run, eventOf(run)), "redelivered start is accepted while RUNNING");
        assertEquals(204, submit(run, result(run)).statusCode());
        String completedAt = db.queryForObject("SELECT completed_at::text FROM analysis_runs WHERE id=?", String.class, run);
        assertEquals(204, submit(run, result(run)).statusCode(), "duplicate result is idempotent");
        assertEquals(completedAt, db.queryForObject("SELECT completed_at::text FROM analysis_runs WHERE id=?", String.class, run));
        assertEquals(409, start(run, eventOf(run)));

        var view = get("/api/v1/analyses/" + run);
        assertEquals("COMPLETED", view.path("status").asString());
        assertEquals(33, view.path("risk").path("score").asInt());
        assertFalse(view.path("risk").path("complete").asBoolean());
        assertFalse(view.path("testsExecuted").asBoolean());
        assertTrue(view.path("latest").asBoolean());
        var expected = result(run);
        assertEquals(expected.path("changes").size(), get("/api/v1/analyses/" + run + "/changes").path("items").size());
        var impact = get("/api/v1/analyses/" + run + "/impact");
        assertEquals(expected.path("nodes").size(), impact.path("nodes").size());
        assertEquals(expected.path("edges").size(), impact.path("edges").size());
        var findings = get("/api/v1/analyses/" + run + "/findings?page=0&size=10");
        assertEquals(expected.path("findings").size(), findings.path("total").asInt());
        assertEquals("GRAPH_PATH", findings.path("items").get(0).path("evidence").get(0).path("evidenceType").asString());
        var tests = get("/api/v1/analyses/" + run + "/tests");
        assertFalse(tests.path("executed").asBoolean());
        assertEquals("SKIPPED", tests.path("tests").get(0).path("status").asString());
        assertEquals(2, count("test_executions"));
        assertEquals(3, db.queryForObject("SELECT count(*) FROM run_transitions WHERE analysis_run_id=?", Integer.class, run));
    }

    @Test void executedTestsAreStoredWithBaselineAndDigest() throws Exception {
        UUID run = webhook(null);
        assertEquals(200, start(run, eventOf(run)));
        var body = result(run);
        var test = (ObjectNode) body.withArray("tests").get(0);
        test.put("status", "FAIL").put("reason", "expected 3").put("durationMs", 41).put("exitCode", 1)
                .put("logExcerpt", "[ERROR] expected 3").put("runnerImageDigest", "sha256:" + "a".repeat(64))
                .put("baseline", "PASS");
        assertEquals(204, submit(run, body).statusCode());
        var view = get("/api/v1/analyses/" + run);
        assertTrue(view.path("testsExecuted").asBoolean());
        assertFalse(view.path("limitations").asString().contains("tests were not executed"));
        var tests = get("/api/v1/analyses/" + run + "/tests");
        assertTrue(tests.path("executed").asBoolean());
        var stored = tests.path("tests").get(0);
        assertEquals("FAIL", stored.path("status").asString());
        assertEquals("PASS", stored.path("baseline").asString());
        assertEquals(41, stored.path("durationMs").asInt());
        assertEquals(1, stored.path("exitCode").asInt());
        assertEquals("[ERROR] expected 3", stored.path("logExcerpt").asString());
        assertEquals("sha256:" + "a".repeat(64), stored.path("runnerImageDigest").asString());
        assertEquals("SKIPPED", tests.path("tests").get(1).path("status").asString());
        assertTrue(tests.path("tests").get(1).path("baseline").isNull());
    }

    @Test void staleEventsAndOutOfOrderCallsAreRejected() throws Exception {
        UUID run = webhook(null);
        assertEquals(409, start(run, UUID.randomUUID().toString()));
        assertEquals(409, submit(run, result(run)).statusCode(), "result before start");
        assertEquals(400, api("POST", "/internal/v1/analyses/" + run + "/start", access.workerToken(),
                "{\"schemaVersion\":2,\"eventId\":\"" + eventOf(run) + "\"}").statusCode());
        assertEquals(404, start(UUID.randomUUID(), eventOf(run)));
    }

    @Test void invalidResultsAreRejectedAtomically() throws Exception {
        UUID run = webhook(null);
        assertEquals(200, start(run, eventOf(run)));
        var unknownField = result(run).put("extra", true);
        assertEquals("INVALID_CONTRACT", json.readTree(submit(run, unknownField).body()).path("code").asString());
        var badEdge = result(run);
        ((ObjectNode) badEdge.withArray("edges").get(0)).put("target", "com.example.Missing#x()");
        assertEquals("INVALID_RESULT_GRAPH", json.readTree(submit(run, badEdge).body()).path("code").asString());
        var executedWithoutDigest = result(run);
        ((ObjectNode) executedWithoutDigest.withArray("tests").get(0)).put("status", "PASS");
        assertEquals("INVALID_CONTRACT", json.readTree(submit(run, executedWithoutDigest).body()).path("code").asString());
        var llmClaim = result(run);
        ((ObjectNode) llmClaim.withArray("findings").get(0)).put("source", "LLM").put("verificationStatus", "STATIC_SUPPORTED");
        assertEquals("INVALID_RESULT", json.readTree(submit(run, llmClaim).body()).path("code").asString());
        assertEquals("RUNNING", status(run));
        for (String table : new String[] {"code_changes", "graph_nodes", "graph_edges", "findings", "test_executions"}) {
            assertEquals(0, count(table), table + " must roll back");
        }
    }

    @Test void supersededRunCannotPublishItsResult() throws Exception {
        UUID first = webhook(null);
        assertEquals(200, start(first, eventOf(first)));
        UUID second = webhook("c".repeat(40));
        assertEquals("SUPERSEDED", status(first));
        assertEquals("RUN_SUPERSEDED", json.readTree(submit(first, result(first)).body()).path("code").asString());
        assertFalse(get("/api/v1/analyses/" + first).path("latest").asBoolean());
        assertTrue(get("/api/v1/analyses/" + second).path("latest").asBoolean());
    }

    @Test void returningToAnEarlierHeadMakesItsRunCurrentAgain() throws Exception {
        UUID first = webhook(null);
        assertEquals(200, start(first, eventOf(first)));
        UUID second = webhook("c".repeat(40));
        assertEquals("SUPERSEDED", status(first));

        assertEquals(first, webhook(null), "same base, head and configuration");
        assertEquals("SUPERSEDED", status(second));
        assertEquals("QUEUED", status(first), "it never finished, so it is queued again");
        assertEquals(2, db.queryForObject("SELECT attempt FROM analysis_runs WHERE id=?", Integer.class, first));
        assertEquals("b".repeat(40), db.queryForObject("SELECT latest_head_sha FROM pull_requests", String.class));
        assertEquals(first, db.queryForObject("SELECT latest_run_id FROM pull_requests", UUID.class));
        assertEquals(200, start(first, eventOf(first)));
        assertEquals(204, submit(first, result(first)).statusCode());

        // A finished run is shown again as it is: same commits, same result.
        UUID third = webhook("d".repeat(40));
        int events = count("outbox_events");
        assertEquals(first, webhook(null));
        assertEquals("COMPLETED", status(first));
        assertEquals("SUPERSEDED", status(third));
        assertEquals(events, count("outbox_events"));
        assertTrue(get("/api/v1/analyses/" + first).path("latest").asBoolean());
    }

    @Test void failedRunCanBeRetriedWithANewEvent() throws Exception {
        UUID run = webhook(null);
        String firstEvent = eventOf(run);
        assertEquals(200, start(run, firstEvent));
        String failed = """
                {"schemaVersion":1,"eventId":"%s","status":"FAILED","errorCode":"INDEXER_TIMEOUT",
                "analysisVersion":"x","risk":null,"summary":{"changedSymbols":0,"potentiallyImpactedSymbols":0,
                "impactedEntrypoints":0,"relatedTests":0,"unresolvedReferences":0,"unparsedFiles":0,"truncated":false,
                "durationMs":0},"changes":[],"nodes":[],"edges":[],"findings":[],"tests":[],"llmInvocations":[],
                "warnings":[]}""".formatted(firstEvent);
        assertEquals(204, api("POST", "/internal/v1/analyses/" + run + "/result", access.workerToken(), failed).statusCode());
        var view = get("/api/v1/analyses/" + run);
        assertEquals("FAILED", view.path("status").asString());
        assertTrue(view.path("risk").isNull());
        assertEquals("INDEXER_TIMEOUT", view.path("errorCode").asString());
        UUID pr = db.queryForObject("SELECT id FROM pull_requests", UUID.class);
        var retried = api("POST", "/api/v1/pulls/" + pr + "/analyses", access.apiToken(), "");
        assertEquals(202, retried.statusCode());
        assertEquals("REQUEUED", json.readTree(retried.body()).path("outcome").asString());
        assertEquals(2, db.queryForObject("SELECT attempt FROM analysis_runs WHERE id=?", Integer.class, run));
        assertEquals(2, count("outbox_events"));
        assertEquals(409, start(run, firstEvent), "the old attempt's event is stale");
        assertEquals(200, start(run, eventOf(run)));
        var again = api("POST", "/api/v1/pulls/" + pr + "/analyses", access.apiToken(), "");
        assertEquals("EXISTING_RUN", json.readTree(again.body()).path("outcome").asString());
    }

    @Test void readApisArePaginatedAndScopedToTheAllowlist() throws Exception {
        UUID run = webhook(null);
        assertEquals(200, start(run, eventOf(run)));
        assertEquals(204, submit(run, result(run)).statusCode());
        var repos = get("/api/v1/repositories");
        assertEquals(1, repos.path("total").asInt());
        String repoId = repos.path("items").get(0).path("id").asString();
        var pulls = get("/api/v1/repositories/" + repoId + "/pulls?size=5");
        assertEquals(33, pulls.path("items").get(0).path("latestRun").path("riskScore").asInt());
        String prId = pulls.path("items").get(0).path("id").asString();
        var pull = get("/api/v1/pulls/" + prId);
        assertEquals(1, pull.path("runs").size());
        assertTrue(pull.path("installationId").isMissingNode(), "internal identifiers are not exposed");
        assertEquals(400, api("GET", "/api/v1/repositories?size=0", access.apiToken(), null).statusCode());
        assertEquals(400, api("GET", "/api/v1/repositories?size=101", access.apiToken(), null).statusCode());
        String finding = get("/api/v1/analyses/" + run + "/findings").path("items").get(0).path("id").asString();

        db.update("UPDATE repositories SET github_repo_id=9999");
        assertEquals(0, get("/api/v1/repositories").path("total").asInt());
        for (String path : new String[] {"/api/v1/analyses/" + run, "/api/v1/analyses/" + run + "/findings",
                "/api/v1/pulls/" + prId, "/api/v1/repositories/" + repoId + "/pulls"}) {
            assertEquals(404, api("GET", path, access.apiToken(), null).statusCode(), path);
        }
        assertEquals(404, api("POST", "/api/v1/findings/" + finding + "/feedback", access.apiToken(),
                "{\"decision\":\"TRUE_POSITIVE\"}").statusCode());
    }

    @Test void feedbackIsValidatedAndKeptAsHistory() throws Exception {
        UUID run = webhook(null);
        assertEquals(200, start(run, eventOf(run)));
        assertEquals(204, submit(run, result(run)).statusCode());
        String finding = get("/api/v1/analyses/" + run + "/findings").path("items").get(0).path("id").asString();
        String path = "/api/v1/findings/" + finding + "/feedback";
        assertEquals(201, api("POST", path, access.apiToken(), "{\"decision\":\"FALSE_POSITIVE\",\"comment\":\"dead code\"}").statusCode());
        assertEquals(201, api("POST", path, access.apiToken(), "{\"decision\":\"TRUE_POSITIVE\"}").statusCode());
        assertEquals(400, api("POST", path, access.apiToken(), "{\"decision\":\"MAYBE\"}").statusCode());
        assertEquals(400, api("POST", path, access.apiToken(), "{\"decision\":\"TRUE_POSITIVE\",\"userId\":\"x\"}").statusCode());
        assertEquals(400, api("POST", path, access.apiToken(), "{\"decision\":\"TRUE_POSITIVE\",\"comment\":\"" + "x".repeat(1001) + "\"}").statusCode());
        var item = get("/api/v1/analyses/" + run + "/findings").path("items").get(0);
        assertEquals("TRUE_POSITIVE", item.path("latestFeedback").asString());
        assertEquals(2, item.path("feedbackCount").asInt());
    }
}
