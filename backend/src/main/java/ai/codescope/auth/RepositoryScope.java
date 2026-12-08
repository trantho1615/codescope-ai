package ai.codescope.auth;

import java.util.ArrayList;
import java.util.Collections;
import java.util.List;
import org.springframework.stereotype.Component;

/**
 * Builds the SQL predicate restricting rows to allowlisted installation/repository pairs, so
 * authorization happens in the query (no fetch-then-filter, no IDOR through guessed IDs).
 * Expects aliases {@code i} (github_installations) and {@code repo} (repositories).
 */
@Component
public class RepositoryScope {
    private final LocalAccess access;

    public RepositoryScope(LocalAccess access) { this.access = access; }

    public String predicate() {
        String tuples = String.join(",", Collections.nCopies(access.pairs().size(), "(?,?)"));
        return "repo.active AND (i.github_installation_id, repo.github_repo_id) IN (" + tuples + ")";
    }

    public List<Object> parameters() {
        List<Object> values = new ArrayList<>();
        for (long[] pair : access.pairs()) {
            values.add(pair[0]);
            values.add(pair[1]);
        }
        return values;
    }

    /** Parameters for the predicate followed by {@code extra} positional values. */
    public Object[] with(Object... extra) {
        List<Object> values = new ArrayList<>(List.of(extra));
        values.addAll(0, parameters());
        return values.toArray();
    }
}
