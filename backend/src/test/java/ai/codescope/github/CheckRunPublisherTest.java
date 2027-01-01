package ai.codescope.github;

import static org.junit.jupiter.api.Assertions.*;

import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import org.junit.jupiter.api.Test;

class CheckRunPublisherTest {
    private final CheckRunPublisher publisher = new CheckRunPublisher(null, null, "https://ui.example/");

    private static Map<String, Object> finding(String severity, String file, Integer line) {
        Map<String, Object> f = new HashMap<>();
        f.put("title", "Endpoint | affected");
        f.put("severity", severity);
        f.put("verification_status", "STATIC_SUPPORTED");
        f.put("file_path", file);
        f.put("line_start", line);
        f.put("line_end", null);
        f.put("description", "d");
        return f;
    }

    @Test
    @SuppressWarnings("unchecked")
    void neverBlocksAndCapsAnnotations() {
        UUID run = UUID.randomUUID();
        List<Map<String, Object>> findings = new ArrayList<>();
        for (int i = 0; i < 60; i++) findings.add(finding(i % 2 == 0 ? "HIGH" : "LOW", "src/A.java", i + 1));
        findings.add(finding("MEDIUM", null, null));
        Map<String, Object> run1 = Map.of("status", "COMPLETED", "head_sha", "b".repeat(40), "risk_score", 72,
                "risk_level", "HIGH", "scoring_version", "heuristic-v1");
        var check = publisher.payload(run, run1, findings, Map.of("SKIPPED", 2L));
        assertEquals("neutral", check.get("conclusion"));
        assertEquals("https://ui.example/runs/" + run, check.get("details_url"));
        var output = (Map<String, Object>) check.get("output");
        var annotations = (List<Map<String, Object>>) output.get("annotations");
        assertEquals(CheckRunPublisher.MAX_ANNOTATIONS, annotations.size());
        assertEquals("warning", annotations.get(0).get("annotation_level"));
        assertEquals("notice", annotations.get(1).get("annotation_level"));
        assertEquals(1, annotations.get(0).get("end_line"));
        assertTrue(((String) output.get("title")).contains("tests not executed"));
        assertTrue(((String) output.get("summary")).contains("Endpoint \\| affected"));
    }

    @Test
    @SuppressWarnings("unchecked")
    void failedRunsHaveNoScoreInTitle() {
        Map<String, Object> failed = new HashMap<>(Map.of("status", "FAILED", "head_sha", "c".repeat(40)));
        failed.put("risk_score", null);
        var check = publisher.payload(UUID.randomUUID(), failed, List.of(), Map.of());
        assertEquals("Analysis failed", ((Map<String, Object>) check.get("output")).get("title"));
    }

    @Test
    @SuppressWarnings("unchecked")
    void executedTestsAreCountedInTitleAndSummary() {
        Map<String, Object> run = Map.of("status", "COMPLETED", "head_sha", "d".repeat(40), "risk_score", 61,
                "risk_level", "HIGH", "scoring_version", "heuristic-v2");
        var check = publisher.payload(UUID.randomUUID(), run, List.of(), Map.of("PASS", 3L, "FAIL", 1L, "SKIPPED", 1L));
        var output = (Map<String, Object>) check.get("output");
        assertEquals("Risk 61/100 (HIGH, heuristic-v2, 4 of 5 tests executed)", output.get("title"));
        assertTrue(((String) output.get("summary")).contains("Tests: 3 passed, 1 failed, 0 errored, 0 timed out, 1 skipped."));
        assertFalse(((String) output.get("summary")).contains("not executed"));
        assertEquals("neutral", check.get("conclusion"));
    }
}
