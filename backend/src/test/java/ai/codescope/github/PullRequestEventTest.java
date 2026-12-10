package ai.codescope.github;

import static org.junit.jupiter.api.Assertions.*;
import ai.codescope.api.ApiException;
import java.nio.file.Files;
import java.nio.file.Path;
import org.junit.jupiter.api.Test;
import tools.jackson.databind.json.JsonMapper;

class PullRequestEventTest {
    private final JsonMapper json = JsonMapper.builder().build();
    private String fixture() throws Exception { return Files.readString(Path.of("../benchmark/fixtures/pull-request-opened.json")); }
    @Test void validatesFullCommitIdentity() throws Exception {
        var parsed = PullRequestEvent.parse(json.readTree(fixture()));
        assertEquals(7, parsed.number());
        assertEquals("a".repeat(40), parsed.baseSha());
        assertEquals(2001, parsed.repositoryId());
    }
    @Test void rejectsShortShasAndMismatchedBaseRepository() throws Exception {
        assertThrows(ApiException.class, () -> PullRequestEvent.parse(json.readTree(fixture().replace("b".repeat(40), "short"))));
        assertThrows(ApiException.class, () -> PullRequestEvent.parse(json.readTree(fixture().replace("\"repo\": {\"id\": 2001}", "\"repo\": {\"id\": 9999}"))));
    }
    @Test void rejectsTraversalShapedRepositoryNames() throws Exception {
        for (String name : new String[] {"../sample", "codescope-fixtures/..", "./x", "a/b/c"}) {
            assertThrows(ApiException.class, () -> PullRequestEvent.parse(json.readTree(
                    fixture().replace("codescope-fixtures/sample", name))), name);
        }
    }
    @Test void rejectsNonIntegralIdentifiersAndMissingFields() throws Exception {
        assertThrows(ApiException.class, () -> PullRequestEvent.parse(json.readTree(fixture().replace("1001", "1001.5"))));
        assertThrows(ApiException.class, () -> PullRequestEvent.parse(json.readTree("{}")));
    }
}
