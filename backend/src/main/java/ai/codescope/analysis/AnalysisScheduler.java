package ai.codescope.analysis;

import ai.codescope.api.ApiException;
import ai.codescope.observability.TraceLink;
import io.micrometer.core.instrument.MeterRegistry;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.time.Instant;
import java.util.HexFormat;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.UUID;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Propagation;
import org.springframework.transaction.annotation.Transactional;
import tools.jackson.databind.ObjectMapper;

/**
 * Creates analysis runs idempotently per (PR, base, head, config), supersedes older active runs of the
 * same PR, and enqueues AnalysisRequestedV2 in the same transaction (transactional outbox).
 */
@Service
public class AnalysisScheduler {
    public static final String CONFIG = "static-v3;base=merge-base;calls=5;rules=3;scoring=heuristic-v2";
    private final JdbcTemplate db;
    private final ObjectMapper json;
    private final MeterRegistry meters;
    private final String configHash;
    private final TraceLink traces;

    /** {@code configTag} names the operator settings that change a result, so changing one re-analyses a PR. */
    public AnalysisScheduler(JdbcTemplate db, ObjectMapper json, MeterRegistry meters, TraceLink traces,
                             @Value("${codescope.analysis-config-tag:}") String configTag) {
        this.db = db; this.json = json; this.meters = meters; this.traces = traces;
        this.configHash = configHash(configTag);
    }

    public record Target(UUID pullRequestId, UUID repositoryId, long installationId, long githubRepositoryId,
                         String fullName, int prNumber, String baseSha, String headSha) {}

    public record Scheduled(String outcome, UUID runId) {}

    @Transactional(propagation = Propagation.MANDATORY)
    public Scheduled schedule(Target target, UUID correlationId, String actor) {
        db.queryForObject("SELECT id FROM pull_requests WHERE id=? FOR UPDATE", UUID.class, target.pullRequestId());
        UUID run = UUID.randomUUID();
        int created = db.update("""
                INSERT INTO analysis_runs(id, pull_request_id, base_sha, head_sha, analyzer_config_hash, status,
                    execution_mode, scoring_version)
                VALUES (?, ?, ?, ?, ?, 'QUEUED', 'STATIC', 'heuristic-v2')
                ON CONFLICT (pull_request_id, base_sha, head_sha, analyzer_config_hash) DO NOTHING
                """, run, target.pullRequestId(), target.baseSha(), target.headSha(), configHash);
        if (created == 0) {
            UUID existing = db.queryForObject("""
                    SELECT id FROM analysis_runs WHERE pull_request_id=? AND base_sha=? AND head_sha=?
                    AND analyzer_config_hash=? FOR UPDATE""", UUID.class,
                    target.pullRequestId(), target.baseSha(), target.headSha(), configHash);
            makeCurrent(existing, target, actor);
            // The PR went back to this head (A -> B -> A) before its run had finished.
            var superseded = db.queryForList("SELECT attempt FROM analysis_runs WHERE id=? AND status='SUPERSEDED'",
                    Integer.class, existing);
            if (superseded.isEmpty()) return new Scheduled("EXISTING_RUN", existing);
            return requeue(existing, target, "SUPERSEDED", superseded.getFirst(), correlationId, actor, "HEAD_RETURNED");
        }
        transition(run, null, "QUEUED", actor, "SCHEDULED");
        makeCurrent(run, target, actor);
        enqueue(run, target, 1, correlationId);
        meters.counter("codescope.runs.scheduled").increment();
        return new Scheduled("QUEUED", run);
    }

    /** Points the PR at the run and its commits, and supersedes every other run that is still active. */
    private void makeCurrent(UUID run, Target target, String actor) {
        var superseded = db.queryForList("""
                UPDATE analysis_runs SET status='SUPERSEDED', updated_at=now()
                WHERE pull_request_id=? AND id<>? AND status IN ('QUEUED','RUNNING') RETURNING id
                """, UUID.class, target.pullRequestId(), run);
        for (UUID old : superseded) transition(old, null, "SUPERSEDED", actor, "NEWER_HEAD");
        db.update("""
                UPDATE pull_requests SET latest_run_id=?, latest_head_sha=?, latest_base_sha=?, updated_at=now()
                WHERE id=?""", run, target.headSha(), target.baseSha(), target.pullRequestId());
    }

    /** Re-queues a FAILED run with a new attempt and a new event; other states are left untouched. */
    @Transactional(propagation = Propagation.MANDATORY)
    public Scheduled retry(UUID runId, Target target, UUID correlationId, String actor) {
        var rows = db.query("SELECT status, attempt FROM analysis_runs WHERE id=? FOR UPDATE",
                (rs, i) -> new Object[] {rs.getString(1), rs.getInt(2)}, runId);
        if (rows.isEmpty()) throw new ApiException(404, "RUN_NOT_FOUND", "Analysis run not found");
        String status = (String) rows.getFirst()[0];
        int attempt = (int) rows.getFirst()[1];
        if (!status.equals("FAILED")) return new Scheduled("EXISTING_RUN", runId);
        if (attempt >= 5) throw new ApiException(409, "RETRY_LIMIT_REACHED", "Run failed 5 times; investigate first");
        return requeue(runId, target, status, attempt, correlationId, actor, "RETRY");
    }

    private Scheduled requeue(UUID runId, Target target, String from, int attempt, UUID correlationId, String actor,
                              String reason) {
        db.update("""
                UPDATE analysis_runs SET status='QUEUED', attempt=?, started_at=NULL, completed_at=NULL,
                error_code=NULL, error_message_sanitized=NULL, updated_at=now() WHERE id=?""", attempt + 1, runId);
        transition(runId, from, "QUEUED", actor, reason);
        // An older attempt's event that was never relayed must not be delivered after the new one.
        db.update("""
                UPDATE outbox_events SET published_at=now(), last_error='SUPERSEDED_BY_RETRY'
                WHERE aggregate_id=? AND event_type='AnalysisRequestedV2' AND published_at IS NULL""", runId);
        enqueue(runId, target, attempt + 1, correlationId);
        return new Scheduled("REQUEUED", runId);
    }

    private void enqueue(UUID run, Target target, int attempt, UUID correlationId) {
        UUID eventId = UUID.randomUUID();
        Map<String, Object> payload = new LinkedHashMap<>();
        payload.put("schemaVersion", 2);
        payload.put("eventType", "AnalysisRequestedV2");
        payload.put("eventId", eventId);
        payload.put("correlationId", correlationId);
        payload.put("occurredAt", Instant.now().toString());
        payload.put("runId", run);
        payload.put("repositoryId", target.repositoryId());
        payload.put("installationId", target.installationId());
        payload.put("githubRepositoryId", target.githubRepositoryId());
        payload.put("repositoryFullName", target.fullName());
        payload.put("prNumber", target.prNumber());
        payload.put("baseSha", target.baseSha());
        payload.put("headSha", target.headSha());
        payload.put("analyzerConfigHash", configHash);
        payload.put("attempt", attempt);
        db.update("""
                INSERT INTO outbox_events(id, aggregate_type, aggregate_id, event_type, payload, traceparent)
                VALUES (?, 'ANALYSIS_RUN', ?, 'AnalysisRequestedV2', ?::jsonb, ?)
                """, eventId, run, json.writeValueAsString(payload), traces.current());
        db.update("UPDATE analysis_runs SET current_event_id=? WHERE id=?", eventId, run);
    }

    void transition(UUID run, String from, String to, String actor, String reason) {
        db.update("""
                INSERT INTO run_transitions(id, analysis_run_id, from_status, to_status, actor, reason)
                VALUES (?, ?, ?, ?, ?, ?)""", UUID.randomUUID(), run, from, to, actor, reason);
        meters.counter("codescope.runs.transitions", "to", to).increment();
    }

    static String configHash(String configTag) {
        return sha256(configTag.isBlank() ? CONFIG : CONFIG + ";" + configTag);
    }

    static String sha256(String value) {
        try {
            return HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256")
                    .digest(value.getBytes(StandardCharsets.UTF_8)));
        } catch (NoSuchAlgorithmException e) {
            throw new ExceptionInInitializerError(e);
        }
    }
}
