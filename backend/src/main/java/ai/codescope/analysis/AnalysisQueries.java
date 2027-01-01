package ai.codescope.analysis;

import ai.codescope.api.ApiException;
import ai.codescope.api.Page;
import ai.codescope.auth.RepositoryScope;
import java.sql.ResultSet;
import java.sql.SQLException;
import java.sql.Timestamp;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.ObjectMapper;

/** Read-only report queries. Every query is scoped to allowlisted repositories in SQL. */
@Service
public class AnalysisQueries {
    static final String RUN_JOIN = """
            FROM analysis_runs r JOIN pull_requests pr ON pr.id=r.pull_request_id
            JOIN repositories repo ON repo.id=pr.repository_id
            JOIN github_installations i ON i.id=repo.installation_id""";
    private static final String LIMITATIONS_STATIC = "Static analysis only: call resolution is best-effort "
            + "(reflection, DI, dynamic dispatch may hide edges), impact is bounded by depth, and tests were not executed.";
    private static final String LIMITATIONS_EXECUTED = "Call resolution is best-effort (reflection, DI, dynamic "
            + "dispatch may hide edges) and impact is bounded by depth. Selected tests ran once in an isolated, "
            + "network-less sandbox; a failure is attributed to the change only when the same test passed on the base.";
    private static final String EXECUTED = """
            EXISTS (SELECT 1 FROM test_executions te WHERE te.analysis_run_id=r.id AND te.status<>'SKIPPED')""";
    private static final String LIMITATIONS_STUB = "Infrastructure stub only; source analysis and tests have not run.";

    private final JdbcTemplate db;
    private final RepositoryScope scope;
    private final ObjectMapper json;

    public AnalysisQueries(JdbcTemplate db, RepositoryScope scope, ObjectMapper json) {
        this.db = db; this.scope = scope; this.json = json;
    }

    public Map<String, Object> run(UUID runId) {
        var rows = db.query("SELECT r.*, pr.pr_number, pr.latest_run_id, repo.full_name, repo.id AS repository_id, "
                + EXECUTED + " AS tests_executed " + RUN_JOIN + " WHERE " + scope.predicate() + " AND r.id=?", (rs, i) -> runView(rs), scope.with(runId));
        if (rows.isEmpty()) throw notFound();
        return rows.getFirst();
    }

    Map<String, Object> runView(ResultSet rs) throws SQLException {
        Map<String, Object> view = new LinkedHashMap<>();
        UUID id = rs.getObject("id", UUID.class);
        String mode = rs.getString("execution_mode");
        view.put("id", id);
        view.put("pullRequestId", rs.getObject("pull_request_id", UUID.class));
        view.put("repositoryId", rs.getObject("repository_id", UUID.class));
        view.put("repository", rs.getString("full_name"));
        view.put("prNumber", rs.getInt("pr_number"));
        view.put("baseSha", rs.getString("base_sha"));
        view.put("headSha", rs.getString("head_sha"));
        view.put("status", rs.getString("status"));
        view.put("executionMode", mode);
        view.put("attempt", rs.getInt("attempt"));
        view.put("latest", id.equals(rs.getObject("latest_run_id", UUID.class)));
        view.put("analysisVersion", rs.getString("analysis_version"));
        Object score = rs.getObject("risk_score");
        if (score == null) {
            view.put("risk", null);
        } else {
            Map<String, Object> risk = new LinkedHashMap<>();
            risk.put("score", ((Number) score).intValue());
            risk.put("level", rs.getString("risk_level"));
            risk.put("scoringVersion", rs.getString("scoring_version"));
            risk.put("complete", rs.getBoolean("risk_complete"));
            risk.put("missing", tree(rs.getString("risk_missing")));
            risk.put("components", tree(rs.getString("risk_components")));
            risk.put("note", "Heuristic ranking aid, not a probability of a defect.");
            view.put("risk", risk);
        }
        view.put("summary", tree(rs.getString("summary")));
        boolean executed = rs.getBoolean("tests_executed");
        view.put("testsExecuted", executed);
        view.put("warnings", tree(rs.getString("warnings")));
        view.put("errorCode", rs.getString("error_code"));
        view.put("limitations", mode.equals("STUB") ? LIMITATIONS_STUB : executed ? LIMITATIONS_EXECUTED : LIMITATIONS_STATIC);
        view.put("createdAt", iso(rs.getTimestamp("created_at")));
        view.put("startedAt", iso(rs.getTimestamp("started_at")));
        view.put("completedAt", iso(rs.getTimestamp("completed_at")));
        return view;
    }

    public List<Map<String, Object>> changes(UUID runId) {
        run(runId);
        return db.query("""
                SELECT file_path, change_type, symbol_key, symbol_type, old_signature, new_signature, start_line,
                end_line, resolution_status FROM code_changes WHERE analysis_run_id=? ORDER BY file_path, symbol_key
                """, (rs, i) -> row(rs, "filePath", "changeType", "symbolKey", "symbolType", "oldSignature",
                "newSignature", "startLine", "endLine", "resolutionStatus"), runId);
    }

    public Map<String, Object> impact(UUID runId) {
        run(runId);
        var nodes = db.query("""
                SELECT symbol_key, node_type, file_path, metadata FROM graph_nodes WHERE analysis_run_id=?
                ORDER BY (metadata->>'depth')::int, symbol_key""", (rs, i) -> {
            Map<String, Object> node = row(rs, "symbolKey", "nodeType", "filePath");
            node.put("metadata", tree(rs.getString("metadata")));
            return node;
        }, runId);
        var edges = db.query("""
                SELECT s.symbol_key, t.symbol_key, e.edge_type, e.resolution_status, e.metadata FROM graph_edges e
                JOIN graph_nodes s ON s.id=e.source_node_id JOIN graph_nodes t ON t.id=e.target_node_id
                WHERE e.analysis_run_id=? ORDER BY 1, 2""", (rs, i) -> {
            Map<String, Object> edge = new LinkedHashMap<>();
            edge.put("source", rs.getString(1));
            edge.put("target", rs.getString(2));
            edge.put("edgeType", rs.getString(3));
            edge.put("resolutionStatus", rs.getString(4));
            edge.put("metadata", tree(rs.getString(5)));
            return edge;
        }, runId);
        Map<String, Object> impact = new LinkedHashMap<>();
        impact.put("nodes", nodes);
        impact.put("edges", edges);
        impact.put("note", "Potentially impacted means a dependency path exists, not that behaviour changed.");
        return impact;
    }

    public Page<Map<String, Object>> findings(UUID runId, Page.Request page) {
        run(runId);
        long total = db.queryForObject("SELECT count(*) FROM findings WHERE analysis_run_id=?", Long.class, runId);
        var findings = db.query("""
                SELECT f.id, f.rule_id, f.title, f.description, f.severity, f.confidence_label, f.verification_status,
                f.file_path, f.line_start, f.line_end, f.source,
                (SELECT fb.decision FROM finding_feedback fb WHERE fb.finding_id=f.id ORDER BY fb.created_at DESC LIMIT 1),
                (SELECT count(*) FROM finding_feedback fb WHERE fb.finding_id=f.id)
                FROM findings f WHERE f.analysis_run_id=?
                ORDER BY CASE f.severity WHEN 'CRITICAL' THEN 0 WHEN 'HIGH' THEN 1 WHEN 'MEDIUM' THEN 2
                WHEN 'LOW' THEN 3 ELSE 4 END, f.ordinal LIMIT ? OFFSET ?""", (rs, i) -> {
            Map<String, Object> f = row(rs, "id", "ruleId", "title", "description", "severity", "confidenceLabel",
                    "verificationStatus", "filePath", "lineStart", "lineEnd", "source");
            f.put("latestFeedback", rs.getString(12));
            f.put("feedbackCount", rs.getLong(13));
            f.put("evidence", new ArrayList<>());
            return f;
        }, runId, page.size(), page.offset());
        Map<Object, Map<String, Object>> byId = new HashMap<>();
        findings.forEach(f -> byId.put(f.get("id"), f));
        if (!byId.isEmpty()) {
            String marks = String.join(",", java.util.Collections.nCopies(byId.size(), "?"));
            db.query("SELECT finding_id, evidence_type, source_ref, payload FROM evidence WHERE finding_id IN (" + marks
                    + ") ORDER BY created_at, id", rs -> {
                Map<String, Object> e = new LinkedHashMap<>();
                e.put("evidenceType", rs.getString(2));
                e.put("sourceRef", rs.getString(3));
                e.put("payload", tree(rs.getString(4)));
                @SuppressWarnings("unchecked")
                var list = (List<Object>) byId.get(rs.getObject(1, UUID.class)).get("evidence");
                list.add(e);
            }, byId.keySet().toArray());
        }
        return new Page<>(findings, page.page(), page.size(), total);
    }

    public Map<String, Object> tests(UUID runId) {
        run(runId);
        var tests = db.query("""
                SELECT test_identifier, status, reason, selected_because, duration_ms, exit_code, log_excerpt_sanitized,
                runner_image_digest, baseline_status
                FROM test_executions WHERE analysis_run_id=? ORDER BY test_identifier""", (rs, i) -> {
            Map<String, Object> t = row(rs, "testIdentifier", "status", "reason");
            t.put("selectedBecause", tree(rs.getString("selected_because")));
            t.put("durationMs", rs.getObject("duration_ms"));
            t.put("exitCode", rs.getObject("exit_code"));
            t.put("logExcerpt", rs.getString("log_excerpt_sanitized"));
            t.put("runnerImageDigest", rs.getString("runner_image_digest"));
            t.put("baseline", rs.getString("baseline_status"));
            return t;
        }, runId);
        boolean executed = tests.stream().anyMatch(t -> !"SKIPPED".equals(t.get("status")));
        Map<String, Object> result = new LinkedHashMap<>();
        result.put("executed", executed);
        result.put("note", executed
                ? "Selected tests ran once in an isolated, network-less sandbox. A failure counts as a regression only "
                        + "when the same test passed on the base commit."
                : "Selected tests were not run: the isolated runner is disabled or did not apply to this run.");
        result.put("tests", tests);
        return result;
    }

    static ApiException notFound() { return new ApiException(404, "RUN_NOT_FOUND", "Analysis run not found"); }

    JsonNode tree(String value) { return value == null ? null : json.readTree(value); }

    static String iso(Timestamp timestamp) { return timestamp == null ? null : timestamp.toInstant().toString(); }

    /** Maps columns in order to the given camelCase names. */
    static Map<String, Object> row(ResultSet rs, String... names) throws SQLException {
        Map<String, Object> row = new LinkedHashMap<>();
        for (int i = 0; i < names.length; i++) row.put(names[i], rs.getObject(i + 1));
        return row;
    }
}
