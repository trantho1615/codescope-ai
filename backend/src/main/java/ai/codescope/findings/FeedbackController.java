package ai.codescope.findings;

import ai.codescope.api.ApiException;
import ai.codescope.auth.LocalAccess;
import ai.codescope.auth.RepositoryScope;
import java.time.Instant;
import java.util.Map;
import java.util.Set;
import java.util.UUID;
import org.springframework.http.ResponseEntity;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RestController;
import tools.jackson.databind.JsonNode;

/** Developer feedback on findings. Append-only: history is kept for audit, never overwritten. */
@RestController
public class FeedbackController {
    private static final Set<String> DECISIONS = Set.of("TRUE_POSITIVE", "FALSE_POSITIVE", "NEEDS_REVIEW");
    private final JdbcTemplate db;
    private final RepositoryScope scope;

    public FeedbackController(JdbcTemplate db, RepositoryScope scope) { this.db = db; this.scope = scope; }

    @PostMapping("/api/v1/findings/{findingId}/feedback")
    ResponseEntity<Map<String, Object>> feedback(@PathVariable UUID findingId, @RequestBody JsonNode body) {
        if (body == null || !body.isObject() || !Set.of("decision", "comment").containsAll(body.propertyNames())
                || !DECISIONS.contains(body.path("decision").asString(""))) {
            throw new ApiException(400, "INVALID_FEEDBACK", "decision must be TRUE_POSITIVE, FALSE_POSITIVE or NEEDS_REVIEW");
        }
        JsonNode comment = body.path("comment");
        if (!comment.isMissingNode() && !comment.isNull() && (!comment.isString() || comment.asString().length() > 1000)) {
            throw new ApiException(400, "INVALID_FEEDBACK", "comment must be a string of at most 1000 characters");
        }
        Long visible = db.queryForObject("""
                SELECT count(*) FROM findings f JOIN analysis_runs r ON r.id=f.analysis_run_id
                JOIN pull_requests pr ON pr.id=r.pull_request_id JOIN repositories repo ON repo.id=pr.repository_id
                JOIN github_installations i ON i.id=repo.installation_id WHERE""" + " " + scope.predicate()
                + " AND f.id=?", Long.class, scope.with(findingId));
        if (visible == null || visible == 0) throw new ApiException(404, "FINDING_NOT_FOUND", "Finding not found");
        UUID id = UUID.randomUUID();
        Instant created = db.queryForObject("""
                INSERT INTO finding_feedback(id, finding_id, user_id, decision, comment) VALUES (?,?,?,?,?)
                RETURNING created_at""", (rs, i) -> rs.getTimestamp(1).toInstant(), id, findingId,
                LocalAccess.LOCAL_USER_ID, body.path("decision").asString(), comment.isString() ? comment.asString() : null);
        return ResponseEntity.status(201).body(Map.of("id", id, "findingId", findingId,
                "decision", body.path("decision").asString(), "createdAt", created.toString()));
    }
}
