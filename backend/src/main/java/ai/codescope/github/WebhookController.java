package ai.codescope.github;

import ai.codescope.api.ApiException;
import ai.codescope.auth.LocalAccess;
import jakarta.servlet.http.HttpServletRequest;
import java.io.IOException;
import java.util.Set;
import java.util.UUID;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RestController;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.ObjectMapper;

@RestController
public class WebhookController {
    private static final int MAX_BYTES = 1_048_576;
    private final LocalAccess access;
    private final ObjectMapper json;
    private final WebhookIngestion ingestion;

    public WebhookController(LocalAccess access, ObjectMapper json, WebhookIngestion ingestion) {
        this.access = access; this.json = json; this.ingestion = ingestion;
    }

    @PostMapping("/webhooks/github")
    ResponseEntity<?> receive(HttpServletRequest request) throws IOException {
        byte[] body = request.getInputStream().readNBytes(MAX_BYTES + 1);
        if (body.length > MAX_BYTES) throw new ApiException(413, "PAYLOAD_TOO_LARGE", "Webhook exceeds 1 MiB");
        if (!WebhookSignature.valid(body, request.getHeader("X-Hub-Signature-256"), access.webhookSecret())) {
            throw new ApiException(401, "INVALID_SIGNATURE", "Valid webhook signature required");
        }
        UUID delivery;
        try {
            String rawId = request.getHeader("X-GitHub-Delivery");
            delivery = UUID.fromString(rawId);
            if (!delivery.toString().equalsIgnoreCase(rawId)) throw new IllegalArgumentException();
        }
        catch (RuntimeException e) { throw new ApiException(400, "INVALID_DELIVERY_ID", "UUID delivery ID required"); }
        if (!"pull_request".equals(request.getHeader("X-GitHub-Event"))) return ResponseEntity.noContent().build();
        JsonNode root;
        try { root = json.readTree(body); }
        catch (RuntimeException e) { throw new ApiException(400, "INVALID_JSON", "Malformed JSON payload"); }
        if (root == null || !root.isObject()) throw new ApiException(400, "INVALID_PAYLOAD", "JSON object required");
        JsonNode action = root.path("action");
        if (!action.isString()) throw new ApiException(400, "INVALID_PAYLOAD", "Action required");
        if (!Set.of("opened", "synchronize", "reopened").contains(action.asString())) return ResponseEntity.noContent().build();
        var receipt = ingestion.accept(delivery, PullRequestEvent.parse(root), UUID.fromString((String) request.getAttribute("correlationId")));
        return ResponseEntity.accepted().body(receipt);
    }
}
