package ai.codescope.github;

import ai.codescope.analysis.AnalysisScheduler;
import ai.codescope.api.ApiException;
import ai.codescope.auth.LocalAccess;
import io.micrometer.core.instrument.MeterRegistry;
import java.util.UUID;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

/** Persists a verified pull_request delivery and schedules its run in one transaction. */
@Service
public class WebhookIngestion {
    private final JdbcTemplate db;
    private final LocalAccess access;
    private final AnalysisScheduler scheduler;
    private final MeterRegistry meters;

    public WebhookIngestion(JdbcTemplate db, LocalAccess access, AnalysisScheduler scheduler, MeterRegistry meters) {
        this.db = db; this.access = access; this.scheduler = scheduler; this.meters = meters;
    }

    @Transactional
    public Receipt accept(UUID deliveryId, PullRequestEvent event, UUID correlationId) {
        if (!access.allows(event.installationId(), event.repositoryId())) {
            meters.counter("codescope.webhooks", "outcome", "not_allowed").increment();
            throw new ApiException(403, "REPOSITORY_NOT_ALLOWED", "Repository installation is not allowlisted");
        }
        int inserted = db.update("""
                INSERT INTO webhook_deliveries(id, github_delivery_id, event_type, action, processing_status)
                VALUES (?, ?, 'pull_request', ?, 'ACCEPTED') ON CONFLICT (github_delivery_id) DO NOTHING
                """, UUID.randomUUID(), deliveryId, event.action());
        if (inserted == 0) {
            meters.counter("codescope.webhooks", "outcome", "duplicate").increment();
            return new Receipt("DUPLICATE_DELIVERY", null);
        }
        UUID installation = db.queryForObject("""
                INSERT INTO github_installations(id, github_installation_id, account_login) VALUES (?, ?, ?)
                ON CONFLICT (github_installation_id) DO UPDATE SET account_login=EXCLUDED.account_login, updated_at=now()
                RETURNING id
                """, UUID.class, UUID.randomUUID(), event.installationId(), event.accountLogin());
        UUID repository = db.queryForObject("""
                INSERT INTO repositories(id, github_repo_id, installation_id, full_name, default_branch) VALUES (?, ?, ?, ?, ?)
                ON CONFLICT (github_repo_id) DO UPDATE SET installation_id=EXCLUDED.installation_id,
                full_name=EXCLUDED.full_name, default_branch=EXCLUDED.default_branch, updated_at=now() RETURNING id
                """, UUID.class, UUID.randomUUID(), event.repositoryId(), installation, event.fullName(), event.defaultBranch());
        UUID pr = db.queryForObject("""
                INSERT INTO pull_requests(id, repository_id, pr_number, title, state, latest_head_sha, latest_base_sha)
                VALUES (?, ?, ?, ?, ?, ?, ?) ON CONFLICT (repository_id, pr_number) DO UPDATE SET
                title=EXCLUDED.title, state=EXCLUDED.state, updated_at=now() RETURNING id
                """, UUID.class, UUID.randomUUID(), repository, event.number(), event.title(), event.state(),
                event.headSha(), event.baseSha());
        var scheduled = scheduler.schedule(new AnalysisScheduler.Target(pr, repository, event.installationId(),
                event.repositoryId(), event.fullName(), event.number(), event.baseSha(), event.headSha()),
                correlationId, "webhook");
        meters.counter("codescope.webhooks", "outcome", scheduled.outcome().toLowerCase()).increment();
        return new Receipt(scheduled.outcome(), scheduled.runId());
    }

    public record Receipt(String outcome, UUID runId) {}
}
