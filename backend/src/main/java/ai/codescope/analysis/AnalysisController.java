package ai.codescope.analysis;

import ai.codescope.api.ApiException;
import ai.codescope.api.Page;
import jakarta.servlet.http.HttpServletRequest;
import java.io.IOException;
import java.util.Map;
import java.util.Set;
import java.util.UUID;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.ObjectMapper;

@RestController
public class AnalysisController {
    static final int MAX_RESULT_BYTES = 8 * 1024 * 1024;
    private final AnalysisQueries queries;
    private final RunLifecycle lifecycle;
    private final ObjectMapper json;

    public AnalysisController(AnalysisQueries queries, RunLifecycle lifecycle, ObjectMapper json) {
        this.queries = queries; this.lifecycle = lifecycle; this.json = json;
    }

    @GetMapping("/api/v1/analyses/{runId}")
    Map<String, Object> get(@PathVariable UUID runId) { return queries.run(runId); }

    @GetMapping("/api/v1/analyses/{runId}/changes")
    Map<String, Object> changes(@PathVariable UUID runId) { return Map.of("items", queries.changes(runId)); }

    @GetMapping("/api/v1/analyses/{runId}/impact")
    Map<String, Object> impact(@PathVariable UUID runId) { return queries.impact(runId); }

    @GetMapping("/api/v1/analyses/{runId}/findings")
    Page<Map<String, Object>> findings(@PathVariable UUID runId, @RequestParam(required = false) Integer page,
                                       @RequestParam(required = false) Integer size) {
        return queries.findings(runId, Page.Request.of(page, size));
    }

    @GetMapping("/api/v1/analyses/{runId}/tests")
    Map<String, Object> tests(@PathVariable UUID runId) { return queries.tests(runId); }

    @PostMapping("/internal/v1/analyses/{runId}/start")
    Map<String, Object> start(@PathVariable UUID runId, HttpServletRequest request) throws IOException {
        JsonNode input = read(request, 4096);
        if (!input.isObject() || !input.propertyNames().equals(Set.of("schemaVersion", "eventId"))
                || !input.path("schemaVersion").isIntegralNumber() || input.path("schemaVersion").asInt() != 1) {
            throw new ApiException(400, "INVALID_START", "Valid AnalysisStart request required");
        }
        return lifecycle.start(runId, uuid(input.path("eventId")));
    }

    @PostMapping("/internal/v1/analyses/{runId}/result")
    ResponseEntity<Void> result(@PathVariable UUID runId, HttpServletRequest request) throws IOException {
        lifecycle.complete(runId, read(request, MAX_RESULT_BYTES));
        return ResponseEntity.noContent().build();
    }

    private JsonNode read(HttpServletRequest request, int limit) throws IOException {
        byte[] body = request.getInputStream().readNBytes(limit + 1);
        if (body.length > limit) throw new ApiException(413, "PAYLOAD_TOO_LARGE", "Request exceeds " + limit + " bytes");
        try {
            JsonNode node = json.readTree(body);
            if (node == null || !node.isObject()) throw new IllegalArgumentException();
            return node;
        } catch (RuntimeException e) {
            throw new ApiException(400, "INVALID_JSON", "JSON object required");
        }
    }

    static UUID uuid(JsonNode node) {
        try {
            UUID value = UUID.fromString(node.asString());
            if (!value.toString().equals(node.asString())) throw new IllegalArgumentException();
            return value;
        } catch (RuntimeException e) {
            throw new ApiException(400, "INVALID_EVENT_ID", "Lower-case UUID eventId required");
        }
    }

}
