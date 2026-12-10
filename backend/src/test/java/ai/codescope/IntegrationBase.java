package ai.codescope;

import static org.junit.jupiter.api.Assertions.assertEquals;

import ai.codescope.auth.LocalAccess;
import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.HexFormat;
import java.util.UUID;
import javax.crypto.Mac;
import javax.crypto.spec.SecretKeySpec;
import org.junit.jupiter.api.BeforeEach;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.test.web.server.LocalServerPort;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.context.DynamicPropertyRegistry;
import org.springframework.test.context.DynamicPropertySource;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.ObjectMapper;

/**
 * Real PostgreSQL + RabbitMQ (reserved schema codescope_it and vhost codescope-it). The outbox relay is
 * disabled so tests drive publishing explicitly.
 */
@SpringBootTest(webEnvironment = SpringBootTest.WebEnvironment.RANDOM_PORT,
        properties = {"debug=false", "codescope.rabbit.virtual-host=codescope-it", "spring.rabbitmq.virtual-host=codescope-it",
                "codescope.outbox-enabled=false", "codescope.local-dev-enabled=true",
                "codescope.api-token=integration-api-token-only-123456", "codescope.worker-token=integration-worker-token-123456",
                "codescope.webhook-secret=integration-webhook-secret-123456", "codescope.allowed-github-pairs=1001:2001",
                "spring.flyway.schemas=codescope_it", "spring.flyway.default-schema=codescope_it"})
public abstract class IntegrationBase {
    protected static final String[] TABLES = {"run_transitions", "llm_invocations", "finding_feedback", "evidence",
            "findings", "test_executions", "graph_edges", "graph_nodes", "code_changes", "outbox_events", "analysis_runs",
            "webhook_deliveries", "pull_requests", "repositories", "github_installations"};

    @DynamicPropertySource
    static void database(DynamicPropertyRegistry registry) {
        registry.add("spring.datasource.url", () -> System.getenv().getOrDefault("TEST_DATABASE_URL",
                "jdbc:postgresql://localhost:5432/codescope?currentSchema=codescope_it"));
        registry.add("spring.datasource.username", () -> System.getenv().getOrDefault("TEST_DATABASE_USER", "codescope"));
        registry.add("spring.datasource.password", () -> System.getenv("POSTGRES_PASSWORD"));
        registry.add("spring.rabbitmq.password", () -> System.getenv("RABBITMQ_PASSWORD"));
        registry.add("codescope.rabbit.password", () -> System.getenv("RABBITMQ_PASSWORD"));
        registry.add("spring.rabbitmq.host", () -> System.getenv().getOrDefault("RABBITMQ_HOST", "localhost"));
        registry.add("codescope.rabbit.host", () -> System.getenv().getOrDefault("RABBITMQ_HOST", "localhost"));
    }

    @LocalServerPort protected int port;
    @Autowired protected JdbcTemplate db;
    @Autowired protected ObjectMapper json;
    @Autowired protected LocalAccess access;
    protected final HttpClient http = HttpClient.newHttpClient();
    protected byte[] fixture;

    @BeforeEach
    void resetDatabase() throws Exception {
        assertEquals("codescope_it", db.queryForObject("SELECT current_schema()", String.class));
        db.execute("TRUNCATE " + String.join(", ", TABLES) + " CASCADE");
        fixture = Files.readAllBytes(Path.of("../benchmark/fixtures/pull-request-opened.json"));
    }

    protected int count(String table) { return db.queryForObject("SELECT count(*) FROM " + table, Integer.class); }

    protected String sign(byte[] body) throws Exception {
        Mac mac = Mac.getInstance("HmacSHA256");
        mac.init(new SecretKeySpec(access.webhookSecret().getBytes(StandardCharsets.UTF_8), "HmacSHA256"));
        return "sha256=" + HexFormat.of().formatHex(mac.doFinal(body));
    }

    protected HttpResponse<String> send(byte[] body, String delivery, String signature, String event) throws Exception {
        var request = HttpRequest.newBuilder(URI.create("http://localhost:" + port + "/webhooks/github"))
                .header("Content-Type", "application/json").header("X-GitHub-Delivery", delivery)
                .header("X-GitHub-Event", event).POST(HttpRequest.BodyPublishers.ofByteArray(body));
        if (signature != null) request.header("X-Hub-Signature-256", signature);
        return http.send(request.build(), HttpResponse.BodyHandlers.ofString());
    }

    /** Sends the fixture webhook with an optional head SHA override; returns the run ID. */
    protected UUID webhook(String headSha) throws Exception {
        byte[] body = headSha == null ? fixture
                : new String(fixture, StandardCharsets.UTF_8).replace("b".repeat(40), headSha).getBytes(StandardCharsets.UTF_8);
        var response = send(body, UUID.randomUUID().toString(), sign(body), "pull_request");
        assertEquals(202, response.statusCode(), response.body());
        return UUID.fromString(json.readTree(response.body()).path("runId").asString());
    }

    protected HttpResponse<String> api(String method, String path, String token, String body) throws Exception {
        var request = HttpRequest.newBuilder(URI.create("http://localhost:" + port + path));
        if (token != null) request.header("Authorization", "Bearer " + token);
        if (body == null && method.equals("GET")) request.GET();
        else request.header("Content-Type", "application/json")
                .method(method, HttpRequest.BodyPublishers.ofString(body == null ? "" : body));
        return http.send(request.build(), HttpResponse.BodyHandlers.ofString());
    }

    protected JsonNode get(String path) throws Exception {
        var response = api("GET", path, access.apiToken(), null);
        assertEquals(200, response.statusCode(), response.body());
        return json.readTree(response.body());
    }
}
