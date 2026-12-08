package ai.codescope.repository;

import ai.codescope.analysis.AnalysisScheduler;
import ai.codescope.api.ApiException;
import ai.codescope.api.Page;
import ai.codescope.auth.RepositoryScope;
import jakarta.servlet.http.HttpServletRequest;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.UUID;
import org.springframework.http.ResponseEntity;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.support.TransactionTemplate;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

@RestController
public class RepositoryController {
    private static final String REPO_JOIN = " FROM repositories repo JOIN github_installations i ON i.id=repo.installation_id ";
    private final JdbcTemplate db;
    private final RepositoryScope scope;
    private final AnalysisScheduler scheduler;
    private final TransactionTemplate tx;

    public RepositoryController(JdbcTemplate db, RepositoryScope scope, AnalysisScheduler scheduler, TransactionTemplate tx) {
        this.db = db; this.scope = scope; this.scheduler = scheduler; this.tx = tx;
    }

    @GetMapping("/api/v1/repositories")
    Page<Map<String, Object>> repositories(@RequestParam(required = false) Integer page,
                                           @RequestParam(required = false) Integer size) {
        Page.Request request = Page.Request.of(page, size);
        long total = db.queryForObject("SELECT count(*)" + REPO_JOIN + "WHERE " + scope.predicate(), Long.class,
                scope.with());
        var items = db.query("""
                SELECT repo.id, repo.full_name, repo.default_branch, i.github_installation_id, repo.github_repo_id,
                (SELECT count(*) FROM pull_requests pr WHERE pr.repository_id=repo.id)""" + REPO_JOIN
                + "WHERE " + scope.predicate() + " ORDER BY repo.full_name LIMIT ? OFFSET ?", (rs, i) -> {
            Map<String, Object> repo = new LinkedHashMap<>();
            repo.put("id", rs.getObject(1, UUID.class));
            repo.put("fullName", rs.getString(2));
            repo.put("defaultBranch", rs.getString(3));
            repo.put("installationId", rs.getLong(4));
            repo.put("githubRepositoryId", rs.getLong(5));
            repo.put("pullRequests", rs.getLong(6));
            return repo;
        }, scope.with(request.size(), request.offset()));
        return new Page<>(items, request.page(), request.size(), total);
    }

    @GetMapping("/api/v1/repositories/{repoId}/pulls")
    Page<Map<String, Object>> pulls(@PathVariable UUID repoId, @RequestParam(required = false) Integer page,
                                    @RequestParam(required = false) Integer size) {
        Page.Request request = Page.Request.of(page, size);
        Long visible = db.queryForObject("SELECT count(*)" + REPO_JOIN + "WHERE " + scope.predicate() + " AND repo.id=?",
                Long.class, scope.with(repoId));
        if (visible == null || visible == 0) throw new ApiException(404, "REPOSITORY_NOT_FOUND", "Repository not found");
        long total = db.queryForObject("SELECT count(*) FROM pull_requests WHERE repository_id=?", Long.class, repoId);
        var items = db.query("""
                SELECT pr.id, pr.pr_number, pr.title, pr.state, pr.latest_head_sha, pr.updated_at, r.id, r.status,
                r.risk_score, r.risk_level FROM pull_requests pr LEFT JOIN analysis_runs r ON r.id=pr.latest_run_id
                WHERE pr.repository_id=? ORDER BY pr.updated_at DESC, pr.pr_number DESC LIMIT ? OFFSET ?""",
                (rs, i) -> {
                    Map<String, Object> pr = new LinkedHashMap<>();
                    pr.put("id", rs.getObject(1, UUID.class));
                    pr.put("number", rs.getInt(2));
                    pr.put("title", rs.getString(3));
                    pr.put("state", rs.getString(4));
                    pr.put("headSha", rs.getString(5));
                    pr.put("updatedAt", rs.getTimestamp(6).toInstant().toString());
                    pr.put("latestRun", latest(rs.getObject(7, UUID.class), rs.getString(8), rs.getObject(9), rs.getString(10)));
                    return pr;
                }, repoId, request.size(), request.offset());
        return new Page<>(items, request.page(), request.size(), total);
    }

    @GetMapping("/api/v1/pulls/{prId}")
    Map<String, Object> pull(@PathVariable UUID prId) {
        Map<String, Object> pr = pullRow(prId);
        pr.remove("installationId");
        pr.remove("githubRepositoryId");
        pr.put("runs", db.query("""
                SELECT id, status, head_sha, base_sha, risk_score, risk_level, attempt, created_at, completed_at
                FROM analysis_runs WHERE pull_request_id=? ORDER BY created_at DESC LIMIT 20""", (rs, i) -> {
            Map<String, Object> run = new LinkedHashMap<>();
            run.put("id", rs.getObject(1, UUID.class));
            run.put("status", rs.getString(2));
            run.put("headSha", rs.getString(3));
            run.put("baseSha", rs.getString(4));
            run.put("riskScore", rs.getObject(5));
            run.put("riskLevel", rs.getString(6));
            run.put("attempt", rs.getInt(7));
            run.put("createdAt", rs.getTimestamp(8).toInstant().toString());
            run.put("completedAt", rs.getTimestamp(9) == null ? null : rs.getTimestamp(9).toInstant().toString());
            return run;
        }, prId));
        return pr;
    }

    /** Idempotent: returns the existing run for the PR's current head, re-queuing it only if it FAILED. */
    @PostMapping("/api/v1/pulls/{prId}/analyses")
    ResponseEntity<AnalysisScheduler.Scheduled> analyze(@PathVariable UUID prId, HttpServletRequest request) {
        Map<String, Object> pr = pullRow(prId);
        var target = new AnalysisScheduler.Target(prId, (UUID) pr.get("repositoryId"), (long) pr.get("installationId"),
                (long) pr.get("githubRepositoryId"), (String) pr.get("repository"), (int) pr.get("number"),
                (String) pr.get("baseSha"), (String) pr.get("headSha"));
        UUID correlation = UUID.fromString((String) request.getAttribute("correlationId"));
        var scheduled = tx.execute(status -> {
            var result = scheduler.schedule(target, correlation, "api");
            return result.outcome().equals("EXISTING_RUN") ? scheduler.retry(result.runId(), target, correlation, "api") : result;
        });
        return ResponseEntity.accepted().body(scheduled);
    }

    private Map<String, Object> pullRow(UUID prId) {
        var rows = db.query("""
                SELECT pr.id, pr.pr_number, pr.title, pr.state, pr.latest_head_sha, pr.latest_base_sha, pr.latest_run_id,
                repo.id, repo.full_name, i.github_installation_id, repo.github_repo_id
                FROM pull_requests pr JOIN repositories repo ON repo.id=pr.repository_id
                JOIN github_installations i ON i.id=repo.installation_id WHERE""" + " " + scope.predicate()
                + " AND pr.id=?", (rs, i) -> {
            Map<String, Object> pr = new LinkedHashMap<>();
            pr.put("id", rs.getObject(1, UUID.class));
            pr.put("number", rs.getInt(2));
            pr.put("title", rs.getString(3));
            pr.put("state", rs.getString(4));
            pr.put("headSha", rs.getString(5));
            pr.put("baseSha", rs.getString(6));
            pr.put("latestRunId", rs.getObject(7, UUID.class));
            pr.put("repositoryId", rs.getObject(8, UUID.class));
            pr.put("repository", rs.getString(9));
            pr.put("installationId", rs.getLong(10));
            pr.put("githubRepositoryId", rs.getLong(11));
            return pr;
        }, scope.with(prId));
        if (rows.isEmpty()) throw new ApiException(404, "PULL_REQUEST_NOT_FOUND", "Pull request not found");
        return rows.getFirst();
    }

    private static Map<String, Object> latest(UUID id, String status, Object score, String level) {
        if (id == null) return null;
        Map<String, Object> run = new LinkedHashMap<>();
        run.put("id", id);
        run.put("status", status);
        run.put("riskScore", score);
        run.put("riskLevel", level);
        return run;
    }
}
