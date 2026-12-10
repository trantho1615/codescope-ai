package ai.codescope.auth;

import java.util.Arrays;
import java.util.List;
import java.util.Set;
import java.util.UUID;
import java.util.stream.Collectors;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Component;

/**
 * Development-only access model (ADR 0002/0005): one bearer token for the read API mapped to the
 * seeded {@code local-dev} user, a separate worker token, and an installation:repository allowlist.
 * Refuses to start unless explicitly enabled, so it cannot silently become a public deployment.
 */
@Component
public class LocalAccess {
    public static final UUID LOCAL_USER_ID = UUID.fromString("00000000-0000-4000-8000-00000000d001");
    private final Set<String> allowedPairs;
    private final List<long[]> pairs;
    private final String apiToken;
    private final String workerToken;
    private final String webhookSecret;

    public LocalAccess(@Value("${codescope.local-dev-enabled}") boolean enabled,
                       @Value("${codescope.allowed-github-pairs}") String pairs,
                       @Value("${codescope.api-token}") String apiToken,
                       @Value("${codescope.worker-token}") String workerToken,
                       @Value("${codescope.webhook-secret}") String webhookSecret) {
        if (!enabled) throw new IllegalStateException("Bearer-token access requires LOCAL_DEV_ENABLED=true");
        this.allowedPairs = Arrays.stream(pairs.split(",")).map(String::trim).collect(Collectors.toUnmodifiableSet());
        if (allowedPairs.isEmpty() || allowedPairs.stream().anyMatch(p -> !p.matches("[1-9][0-9]{0,17}:[1-9][0-9]{0,17}"))) {
            throw new IllegalStateException("Configure installation:repository allowlist pairs");
        }
        if (apiToken.length() < 24 || workerToken.length() < 24 || webhookSecret.length() < 24
                || apiToken.equals(workerToken)) {
            throw new IllegalStateException("Distinct API/worker tokens and webhook secret of at least 24 characters required");
        }
        this.pairs = allowedPairs.stream().sorted()
                .map(p -> Arrays.stream(p.split(":")).mapToLong(Long::parseLong).toArray()).toList();
        this.apiToken = apiToken;
        this.workerToken = workerToken;
        this.webhookSecret = webhookSecret;
    }

    public boolean allows(long installation, long repository) { return allowedPairs.contains(installation + ":" + repository); }
    /** Allowlisted {installationId, repositoryId} pairs, for SQL filtering. */
    public List<long[]> pairs() { return pairs; }
    public String apiToken() { return apiToken; }
    public String workerToken() { return workerToken; }
    public String webhookSecret() { return webhookSecret; }
}
