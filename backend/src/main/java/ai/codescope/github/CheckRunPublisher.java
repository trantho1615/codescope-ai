package ai.codescope.github;

import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Component;

/**
 * Publishes a finished run as an informational GitHub Check Run. The conclusion is always "neutral":
 * CodeScope informs review, it never blocks a merge (spec §1.3).
 */
@Component
public class CheckRunPublisher {
    static final int MAX_ANNOTATIONS = 50;
    private final JdbcTemplate db;
    private final GitHubAppClient github;
    private final String uiUrl;

    public CheckRunPublisher(JdbcTemplate db, GitHubAppClient github,
                             @Value("${codescope.public-ui-url:http://localhost:3000}") String uiUrl) {
        this.db = db; this.github = github; this.uiUrl = uiUrl.endsWith("/") ? uiUrl.substring(0, uiUrl.length() - 1) : uiUrl;
    }

    public void publish(UUID runId) {
        var run = db.queryForMap("""
                SELECT r.status, r.head_sha, r.risk_score, r.risk_level, r.scoring_version, r.risk_complete,
                r.risk_missing::text AS risk_missing, r.error_code, repo.full_name,
                i.github_installation_id, repo.github_repo_id
                FROM analysis_runs r JOIN pull_requests pr ON pr.id=r.pull_request_id
                JOIN repositories repo ON repo.id=pr.repository_id JOIN github_installations i ON i.id=repo.installation_id
                WHERE r.id=?""", runId);
        var findings = db.queryForList("""
                SELECT title, severity, verification_status, file_path, line_start, line_end, description
                FROM findings WHERE analysis_run_id=? ORDER BY ordinal""", runId);
        Map<String, Long> tests = new LinkedHashMap<>();
        db.query("SELECT status, count(*) FROM test_executions WHERE analysis_run_id=? GROUP BY status",
                rs -> { tests.put(rs.getString(1), rs.getLong(2)); }, runId);
        String token = github.installationToken((Long) run.get("github_installation_id"), (Long) run.get("github_repo_id"),
                Map.of("checks", "write"));
        github.createCheckRun((String) run.get("full_name"), token, payload(runId, run, findings, tests));
    }

    Map<String, Object> payload(UUID runId, Map<String, Object> run, List<Map<String, Object>> findings,
                                Map<String, Long> tests) {
        long total = tests.values().stream().mapToLong(Long::longValue).sum();
        long skipped = tests.getOrDefault("SKIPPED", 0L);
        long executed = total - skipped;
        boolean failed = "FAILED".equals(run.get("status"));
        boolean incomplete = Boolean.FALSE.equals(run.get("risk_complete"));
        String testNote = executed == 0 ? "tests not executed" : executed + " of " + total + " tests executed";
        String title = run.get("risk_score") == null
                ? "Analysis " + String.valueOf(run.get("status")).toLowerCase()
                : "Risk " + run.get("risk_score") + "/100 (" + run.get("risk_level") + ", " + run.get("scoring_version")
                        + (incomplete ? ", incomplete" : "") + ", " + testNote + ")";
        if (failed) {
            return check(runId, run, title, "The analysis did not finish: " + run.get("error_code") + ". There is no score"
                    + " and no list of findings, which says nothing about the change itself.", List.of());
        }
        StringBuilder summary = new StringBuilder("Change-impact analysis. The score is a heuristic ranking aid, ")
                .append("not a probability of a defect. ");
        if (incomplete) {
            String missing = String.valueOf(run.get("risk_missing")).replaceAll("[\\[\\]\"]", "");
            summary.append("Incomplete score, missing: ").append(missing).append(". ");
        }
        if (executed == 0) {
            summary.append("Tests were selected but not executed.\n\n");
        } else {
            summary.append("Tests: ").append(tests.getOrDefault("PASS", 0L)).append(" passed, ")
                    .append(tests.getOrDefault("FAIL", 0L)).append(" failed, ")
                    .append(tests.getOrDefault("ERROR", 0L)).append(" errored, ")
                    .append(tests.getOrDefault("TIMEOUT", 0L)).append(" timed out, ")
                    .append(skipped).append(" skipped. They ran once in an isolated, network-less sandbox.\n\n");
        }
        summary.append("| Severity | Verification | Finding |\n|---|---|---|\n");
        findings.stream().limit(15).forEach(f -> summary.append("| ").append(f.get("severity")).append(" | ")
                .append(f.get("verification_status")).append(" | ")
                .append(code(String.valueOf(f.get("title")))).append(" |\n"));
        if (findings.isEmpty()) summary.append("| - | - | No findings |\n");
        List<Map<String, Object>> annotations = new ArrayList<>();
        for (var f : findings) {
            if (f.get("file_path") == null || f.get("line_start") == null || annotations.size() >= MAX_ANNOTATIONS) continue;
            Map<String, Object> a = new LinkedHashMap<>();
            a.put("path", f.get("file_path"));
            a.put("start_line", f.get("line_start"));
            a.put("end_line", f.get("line_end") == null ? f.get("line_start") : f.get("line_end"));
            a.put("annotation_level", switch ((String) f.get("severity")) {
                case "HIGH", "CRITICAL", "MEDIUM" -> "warning";
                default -> "notice";
            });
            a.put("title", truncate(oneLine((String) f.get("title")), 255));
            a.put("message", truncate((String) f.get("description"), 64_000));
            annotations.add(a);
        }
        return check(runId, run, title, summary.toString(), annotations);
    }

    private Map<String, Object> check(UUID runId, Map<String, Object> run, String title, String summary,
                                      List<Map<String, Object>> annotations) {
        Map<String, Object> output = new LinkedHashMap<>();
        output.put("title", truncate(title, 255));
        output.put("summary", truncate(summary, 65_000));
        output.put("annotations", annotations);
        Map<String, Object> check = new LinkedHashMap<>();
        check.put("name", "CodeScope AI");
        check.put("head_sha", run.get("head_sha"));
        check.put("external_id", runId.toString());
        check.put("details_url", uiUrl + "/runs/" + runId);
        check.put("status", "completed");
        check.put("conclusion", "neutral");
        check.put("output", output);
        return check;
    }

    private static String oneLine(String value) {
        return value == null ? null : value.replaceAll("[\\s\\p{Cntrl}]+", " ").strip();
    }

    /**
     * A title holds text from the repository, such as a route, and is shown under the app's name. In a code span
     * none of it is rendered as Markdown. The span cannot be closed early, and no pipe can end the table cell.
     */
    private static String code(String value) {
        return '`' + oneLine(value).replace('`', '\'').replace('|', '¦') + '`';
    }

    private static String truncate(String value, int max) {
        return value == null || value.length() <= max ? value : value.substring(0, max);
    }
}
