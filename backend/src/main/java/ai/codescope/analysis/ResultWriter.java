package ai.codescope.analysis;

import ai.codescope.api.ApiException;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.UUID;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Component;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.ObjectMapper;

/** Writes a validated AnalysisResultV1 into the result tables; caller owns the transaction. */
@Component
class ResultWriter {
    private final JdbcTemplate db;
    private final ObjectMapper json;

    ResultWriter(JdbcTemplate db, ObjectMapper json) { this.db = db; this.json = json; }

    void write(UUID run, JsonNode result) {
        changes(run, result.path("changes"));
        Map<String, UUID> nodes = nodes(run, result.path("nodes"));
        edges(run, result.path("edges"), nodes);
        findings(run, result.path("findings"));
        tests(run, result.path("tests"));
        llm(run, result.path("llmInvocations"));
    }

    private void changes(UUID run, JsonNode changes) {
        List<Object[]> rows = new ArrayList<>();
        for (JsonNode c : changes) {
            rows.add(new Object[] {UUID.randomUUID(), run, c.path("filePath").asString(), c.path("changeType").asString(),
                    text(c, "symbolKey"), text(c, "symbolType"), text(c, "oldSignature"), text(c, "newSignature"),
                    integer(c, "startLine"), integer(c, "endLine"), c.path("resolutionStatus").asString()});
        }
        db.batchUpdate("""
                INSERT INTO code_changes(id, analysis_run_id, file_path, change_type, symbol_key, symbol_type,
                old_signature, new_signature, start_line, end_line, resolution_status) VALUES (?,?,?,?,?,?,?,?,?,?,?)
                """, rows);
    }

    private Map<String, UUID> nodes(UUID run, JsonNode nodes) {
        Map<String, UUID> ids = new HashMap<>();
        List<Object[]> rows = new ArrayList<>();
        for (JsonNode n : nodes) {
            UUID id = UUID.randomUUID();
            if (ids.putIfAbsent(n.path("symbolKey").asString(), id) != null) {
                throw new ApiException(400, "INVALID_RESULT_GRAPH", "Duplicate graph node");
            }
            rows.add(new Object[] {id, run, n.path("symbolKey").asString(), n.path("nodeType").asString(),
                    n.path("filePath").asString(), json.writeValueAsString(n.path("metadata"))});
        }
        db.batchUpdate("""
                INSERT INTO graph_nodes(id, analysis_run_id, symbol_key, node_type, file_path, metadata)
                VALUES (?,?,?,?,?,?::jsonb)""", rows);
        return ids;
    }

    private void edges(UUID run, JsonNode edges, Map<String, UUID> nodes) {
        List<Object[]> rows = new ArrayList<>();
        for (JsonNode e : edges) {
            UUID source = nodes.get(e.path("source").asString());
            UUID target = nodes.get(e.path("target").asString());
            if (source == null || target == null || source.equals(target)) {
                throw new ApiException(400, "INVALID_RESULT_GRAPH", "Edge endpoint is not a node of this run");
            }
            rows.add(new Object[] {UUID.randomUUID(), run, source, target, e.path("edgeType").asString(),
                    e.path("resolutionStatus").asString(), json.writeValueAsString(e.path("metadata"))});
        }
        db.batchUpdate("""
                INSERT INTO graph_edges(id, analysis_run_id, source_node_id, target_node_id, edge_type,
                resolution_status, metadata) VALUES (?,?,?,?,?,?,?::jsonb)""", rows);
    }

    private void findings(UUID run, JsonNode findings) {
        List<Object[]> rows = new ArrayList<>();
        List<Object[]> evidence = new ArrayList<>();
        int ordinal = 0;
        for (JsonNode f : findings) {
            String verification = f.path("verificationStatus").asString();
            if (f.path("source").asString().equals("LLM") && !Set.of("HYPOTHESIS", "UNKNOWN").contains(verification)) {
                throw new ApiException(400, "INVALID_RESULT", "LLM findings cannot claim verification");
            }
            UUID id = UUID.randomUUID();
            rows.add(new Object[] {id, run, text(f, "ruleId"), f.path("title").asString(), f.path("description").asString(),
                    f.path("severity").asString(), f.path("confidenceLabel").asString(),
                    f.path("verificationStatus").asString(), text(f, "filePath"), integer(f, "lineStart"),
                    integer(f, "lineEnd"), f.path("source").asString(), ordinal++});
            for (JsonNode e : f.path("evidence")) {
                evidence.add(new Object[] {UUID.randomUUID(), id, e.path("evidenceType").asString(),
                        e.path("sourceRef").asString(), json.writeValueAsString(e.path("payload"))});
            }
        }
        db.batchUpdate("""
                INSERT INTO findings(id, analysis_run_id, rule_id, title, description, severity, confidence_label,
                verification_status, file_path, line_start, line_end, source, ordinal)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""", rows);
        db.batchUpdate("""
                INSERT INTO evidence(id, finding_id, evidence_type, source_ref, payload) VALUES (?,?,?,?,?::jsonb)
                """, evidence);
    }

    private void tests(UUID run, JsonNode tests) {
        List<Object[]> rows = new ArrayList<>();
        for (JsonNode t : tests) {
            String status = t.path("status").asString();
            String digest = text(t, "runnerImageDigest");
            // The contract already requires it; kept here so no code path can store an executed result
            // that does not name the sandbox image which produced it (ADR 0009).
            if (!status.equals("SKIPPED") && digest == null) {
                throw new ApiException(400, "INVALID_RESULT", "Executed tests must name the runner image");
            }
            rows.add(new Object[] {UUID.randomUUID(), run, t.path("testIdentifier").asString(), status,
                    t.path("reason").asString(), json.writeValueAsString(t.path("selectedBecause")),
                    integer(t, "durationMs"), integer(t, "exitCode"), text(t, "logExcerpt"), digest, text(t, "baseline")});
        }
        db.batchUpdate("""
                INSERT INTO test_executions(id, analysis_run_id, test_identifier, status, reason, selected_because,
                duration_ms, exit_code, log_excerpt_sanitized, runner_image_digest, baseline_status)
                VALUES (?,?,?,?,?,?::jsonb,?,?,?,?,?)""", rows);
    }

    private void llm(UUID run, JsonNode calls) {
        List<Object[]> rows = new ArrayList<>();
        for (JsonNode c : calls) {
            rows.add(new Object[] {UUID.randomUUID(), run, c.path("provider").asString(), c.path("modelId").asString(),
                    c.path("promptVersion").asString(), integer(c, "inputTokens"), integer(c, "outputTokens"),
                    c.path("latencyMs").asInt(), c.path("status").asString(),
                    c.path("estimatedCostUsd").isNumber() ? c.path("estimatedCostUsd").decimalValue() : null});
        }
        db.batchUpdate("""
                INSERT INTO llm_invocations(id, analysis_run_id, provider, model_id, prompt_version, input_tokens,
                output_tokens, latency_ms, status, estimated_cost_usd) VALUES (?,?,?,?,?,?,?,?,?,?)""", rows);
    }

    static String text(JsonNode node, String field) {
        JsonNode value = node.path(field);
        return value.isString() ? value.asString() : null;
    }

    static Integer integer(JsonNode node, String field) {
        JsonNode value = node.path(field);
        return value.isIntegralNumber() ? value.asInt() : null;
    }
}
