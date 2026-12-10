package ai.codescope.github;

import static org.junit.jupiter.api.Assertions.*;
import java.nio.charset.StandardCharsets;
import org.junit.jupiter.api.Test;

class WebhookSignatureTest {
    private static final String SIGNATURE = "sha256=757107ea0eb2509fc211221cce984b8a37570b6d7586c22c46f4379c8b043e17";
    @Test void matchesOfficialGitHubTestVector() {
        assertTrue(WebhookSignature.valid("Hello, World!".getBytes(StandardCharsets.UTF_8), SIGNATURE, "It's a Secret to Everybody"));
    }
    @Test void rejectsMissingMalformedAndTamperedSignatures() {
        byte[] body = "Hello, World! ".getBytes(StandardCharsets.UTF_8);
        assertFalse(WebhookSignature.valid(body, SIGNATURE, "It's a Secret to Everybody"));
        assertFalse(WebhookSignature.valid(body, null, "secret"));
        assertFalse(WebhookSignature.valid(body, "sha256=not-hex", "secret"));
    }
}
