package ai.codescope.analysis;

import ai.codescope.api.ApiException;
import ai.codescope.api.ContractValidator;
import ai.codescope.auth.LocalAccess;
import ai.codescope.github.GitHubAppClient;
import ai.codescope.observability.TraceLink;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.Set;
import java.util.UUID;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;
import org.springframework.transaction.support.TransactionTemplate;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.ObjectMapper;

/**
 * Worker-facing state machine: QUEUED -> RUNNING (start) -> COMPLETED | PARTIAL | FAILED (result).
 * Every call is bound to the run's current event; duplicates are idempotent, stale events rejected.
 */
@Service
public class RunLifecycle {
    private static final Logger LOG = LoggerFactory.getLogger(RunLifecycle.class);
    private static final Set<String> FINISHED = Set.of("COMPLETED", "PARTIAL", "FAILED");
    private final JdbcTemplate db;
    private final TransactionTemplate tx;
    private final LocalAccess access;
    private final AnalysisScheduler scheduler;
    private final ResultWriter writer;
    private final ContractValidator contracts;
    private final GitHubAppClient github;
    private final ObjectMapper json;
    private final String sourceMode;
    private final boolean checksEnabled;
    private final TraceLink traces;

    public RunLifecycle(JdbcTemplate db, TransactionTemplate tx, LocalAccess access, AnalysisScheduler scheduler,
                        ResultWriter writer, ContractValidator contracts, GitHubAppClient github, ObjectMapper json,
                        TraceLink traces,
                        @Value("${codescope.source-mode:fixture}") String sourceMode,
                        @Value("${codescope.checks-enabled:false}") boolean checksEnabled) {
        this.db = db; this.tx = tx; this.access = access; this.scheduler = scheduler; this.writer = writer;
        this.contracts = contracts; this.github = github; this.json = json; this.traces = traces;
        if (!Set.of("fixture", "github", "github-public").contains(sourceMode)) {
            throw new IllegalStateException("SOURCE_MODE must be fixture, github or github-public");
        }
        if ((sourceMode.equals("github") || checksEnabled) && !github.configured()) {
            throw new IllegalStateException("SOURCE_MODE=github or CHECKS_ENABLED=true requires GITHUB_APP_ID and GITHUB_APP_PRIVATE_KEY");
        }
        this.sourceMode = sourceMode;
        this.checksEnabled = checksEnabled;
    }

    private record Locked(String status, UUID currentEvent, long installation, long repository, String fullName) {}

    private Locked lock(UUID runId) {
        var rows = db.query("""
                SELECT r.status, r.current_event_id, i.github_installation_id, repo.github_repo_id, repo.full_name, repo.active
                FROM analysis_runs r JOIN pull_requests pr ON pr.id=r.pull_request_id
                JOIN repositories repo ON repo.id=pr.repository_id JOIN github_installations i ON i.id=repo.installation_id
                WHERE r.id=? FOR UPDATE OF r""", (rs, i) -> {
            if (!rs.getBoolean("active") || !access.allows(rs.getLong(3), rs.getLong(4))) return null;
            return new Locked(rs.getString(1), rs.getObject(2, UUID.class), rs.getLong(3), rs.getLong(4), rs.getString(5));
        }, runId);
        if (rows.isEmpty() || rows.getFirst() == null) throw new ApiException(404, "RUN_NOT_FOUND", "Analysis run not found");
        return rows.getFirst();
    }

    private static void requireCurrent(Locked run, UUID eventId) {
        if (!eventId.equals(run.currentEvent())) {
            throw new ApiException(409, "STALE_EVENT", "Event is not the run's current attempt");
        }
    }

    public Map<String, Object> start(UUID runId, UUID eventId) {
        Locked run = tx.execute(status -> {
            Locked locked = lock(runId);
            requireCurrent(locked, eventId);
            switch (locked.status()) {
                case "QUEUED" -> {
                    db.update("UPDATE analysis_runs SET status='RUNNING', started_at=now(), updated_at=now() WHERE id=?", runId);
                    scheduler.transition(runId, "QUEUED", "RUNNING", "worker", "STARTED");
                }
                case "RUNNING" -> LOG.info("run_restarted runId={} reason=REDELIVERY", runId);
                case "SUPERSEDED" -> throw new ApiException(409, "RUN_SUPERSEDED", "A newer head superseded this run");
                default -> throw new ApiException(409, "RUN_ALREADY_FINISHED", "Run already finished");
            }
            return locked;
        });
        Map<String, Object> source = new LinkedHashMap<>();
        if (sourceMode.equals("github")) {
            // Minted after commit: no network call while the run row is locked.
            try {
                String token = github.installationToken(run.installation(), run.repository(), Map.of("contents", "read"));
                source.put("kind", "github");
                source.put("fullName", run.fullName());
                source.put("token", token);
            } catch (GitHubAppClient.GitHubException e) {
                LOG.warn("github_token_failed runId={} status={}", runId, e.status());
                throw new ApiException(503, "GITHUB_UNAVAILABLE", "Could not obtain a repository token");
            }
        } else if (sourceMode.equals("github-public")) {
            // Allowlisted public repository: the worker downloads anonymously, no GitHub App involved.
            source.put("kind", "github-public");
            source.put("fullName", run.fullName());
        } else {
            source.put("kind", "fixture");
        }
        return Map.of("schemaVersion", 1, "runId", runId, "status", "RUNNING", "source", source);
    }

    /** Returns true when the result was stored now, false for an idempotent duplicate. */
    public boolean complete(UUID runId, JsonNode result) {
        contracts.require(ContractValidator.RESULT, result);
        UUID eventId = UUID.fromString(result.path("eventId").asString());
        return Boolean.TRUE.equals(tx.execute(status -> {
            Locked run = lock(runId);
            requireCurrent(run, eventId);
            if (FINISHED.contains(run.status())) return false;
            if (run.status().equals("SUPERSEDED")) throw new ApiException(409, "RUN_SUPERSEDED", "A newer head superseded this run");
            if (!run.status().equals("RUNNING")) throw new ApiException(409, "INVALID_RUN_TRANSITION", "Run was not started");
            String outcome = result.path("status").asString();
            writer.write(runId, result);
            JsonNode risk = result.path("risk");
            boolean scored = risk.isObject();
            db.update("""
                    UPDATE analysis_runs SET status=?, completed_at=now(), updated_at=now(), analysis_version=?,
                    risk_score=?, risk_level=?, scoring_version=?, risk_complete=?, risk_components=?::jsonb,
                    risk_missing=?::jsonb, summary=?::jsonb, warnings=?::jsonb, error_code=?
                    WHERE id=?""", outcome, result.path("analysisVersion").asString(),
                    scored ? risk.path("score").asInt() : null, scored ? risk.path("level").asString() : null,
                    scored ? risk.path("scoringVersion").asString() : "not-scored", scored ? risk.path("complete").asBoolean() : null,
                    scored ? json.writeValueAsString(risk.path("components")) : null,
                    scored ? json.writeValueAsString(risk.path("missing")) : null,
                    json.writeValueAsString(result.path("summary")), json.writeValueAsString(result.path("warnings")),
                    ResultWriter.text(result, "errorCode"), runId);
            scheduler.transition(runId, "RUNNING", outcome, "worker", ResultWriter.text(result, "errorCode"));
            if (checksEnabled) {
                // A request of an earlier attempt may still be waiting. The publisher reads the run when it sends,
                // so that one is reused. DO UPDATE, unlike DO NOTHING, waits while it is being sent right now.
                db.update("""
                        INSERT INTO outbox_events(id, aggregate_type, aggregate_id, event_type, payload, traceparent)
                        VALUES (?, 'ANALYSIS_RUN', ?, 'CheckRunRequestedV1', ?::jsonb, ?)
                        ON CONFLICT (aggregate_id, event_type) WHERE published_at IS NULL
                        DO UPDATE SET attempts=0, next_attempt_at=now()""", UUID.randomUUID(), runId,
                        json.writeValueAsString(Map.of("schemaVersion", 1, "runId", runId)), traces.current());
            }
            return true;
        }));
    }
}
