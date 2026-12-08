package ai.codescope.auth;

import static org.junit.jupiter.api.Assertions.*;
import org.junit.jupiter.api.Test;

class LocalAccessTest {
    private static final String API = "unit-test-read-token-12345678";
    private static final String WORKER = "unit-test-worker-token-123456";
    private static final String SECRET = "unit-test-webhook-secret-1234";
    @Test void requiresExplicitDevelopmentMode() {
        assertThrows(IllegalStateException.class, () -> new LocalAccess(false, "1001:2001", API, WORKER, SECRET));
    }
    @Test void rejectsEmptyAllowlistAndSharedCredentials() {
        assertThrows(IllegalStateException.class, () -> new LocalAccess(true, "", API, WORKER, SECRET));
        assertThrows(IllegalStateException.class, () -> new LocalAccess(true, "1001:2001", API, API, SECRET));
    }
    @Test void authorizesInstallationRepositoryPairRatherThanIndependentIds() {
        var access = new LocalAccess(true, "1001:2001,1002:2002", API, WORKER, SECRET);
        assertTrue(access.allows(1001, 2001));
        assertFalse(access.allows(1001, 2002));
        assertFalse(access.allows(1002, 2001));
    }
}
