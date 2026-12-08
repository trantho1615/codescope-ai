package ai.codescope.github;

import ai.codescope.api.ApiException;
import java.util.Set;
import tools.jackson.databind.JsonNode;

public record PullRequestEvent(String action, long installationId, long repositoryId,
        String accountLogin, String fullName, String defaultBranch, int number, String title,
        String state, String baseSha, String headSha) {
    public static PullRequestEvent parse(JsonNode root) {
        JsonNode repo = root.path("repository");
        JsonNode pr = root.path("pull_request");
        long installation = positive(root.path("installation").path("id"));
        long repository = positive(repo.path("id"));
        long number = positive(root.path("number"));
        if (number > Integer.MAX_VALUE || number != positive(pr.path("number"))
                || repository != positive(pr.path("base").path("repo").path("id"))) invalid();
        String action = text(root.path("action"), 40);
        String state = text(pr.path("state"), 20);
        if (!Set.of("opened", "reopened", "synchronize").contains(action) || !state.equals("open")) invalid();
        String base = text(pr.path("base").path("sha"), 40);
        String head = text(pr.path("head").path("sha"), 40);
        if (!base.matches("[0-9a-f]{40}") || !head.matches("[0-9a-f]{40}")) invalid();
        String name = text(repo.path("full_name"), 201);
        if (!name.matches("(?!\\.\\.?/)[A-Za-z0-9_.-]{1,100}/(?!\\.\\.?$)[A-Za-z0-9_.-]{1,100}")) invalid();
        return new PullRequestEvent(action, installation, repository,
                text(repo.path("owner").path("login"), 100), name,
                text(repo.path("default_branch"), 255), (int) number, text(pr.path("title"), 512), state, base, head);
    }

    private static String text(JsonNode node, int max) {
        if (!node.isString() || node.asString().isBlank() || node.asString().length() > max) invalid();
        return node.asString();
    }
    private static long positive(JsonNode node) {
        if (!node.isIntegralNumber() || !node.canConvertToLong() || node.asLong() <= 0) invalid();
        return node.asLong();
    }
    private static void invalid() { throw new ApiException(400, "INVALID_PAYLOAD", "Invalid pull request metadata"); }
}
