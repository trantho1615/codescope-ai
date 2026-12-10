package ai.codescope.github;

import static org.junit.jupiter.api.Assertions.*;

import com.sun.net.httpserver.HttpServer;
import java.net.InetSocketAddress;
import java.net.http.HttpClient;
import java.nio.charset.StandardCharsets;
import java.security.KeyPair;
import java.security.KeyPairGenerator;
import java.security.Signature;
import java.time.Clock;
import java.time.Instant;
import java.time.ZoneOffset;
import java.util.Base64;
import java.util.List;
import java.util.Map;
import java.util.concurrent.atomic.AtomicReference;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;

class GitHubAppClientTest {
    static final JsonMapper JSON = JsonMapper.builder().build();
    static KeyPair keys;
    static String pkcs8Pem;

    @BeforeAll
    static void keys() throws Exception {
        var generator = KeyPairGenerator.getInstance("RSA");
        generator.initialize(2048);
        keys = generator.generateKeyPair();
        pkcs8Pem = "-----BEGIN PRIVATE KEY-----\n"
                + Base64.getMimeEncoder().encodeToString(keys.getPrivate().getEncoded()) + "\n-----END PRIVATE KEY-----";
    }

    static GitHubAppClient client(String url) {
        Clock clock = Clock.fixed(Instant.parse("2026-12-08T00:00:00Z"), ZoneOffset.UTC);
        return new GitHubAppClient("12345", pkcs8Pem, url, JSON, HttpClient.newHttpClient(), clock);
    }

    @Test
    void jwtIsSignedWithAppKeyAndShortLived() throws Exception {
        String[] parts = client("http://unused").jwt().split("\\.");
        Signature verifier = Signature.getInstance("SHA256withRSA");
        verifier.initVerify(keys.getPublic());
        verifier.update((parts[0] + "." + parts[1]).getBytes(StandardCharsets.US_ASCII));
        assertTrue(verifier.verify(Base64.getUrlDecoder().decode(parts[2])));
        JsonNode claims = JSON.readTree(Base64.getUrlDecoder().decode(parts[1]));
        assertEquals("12345", claims.path("iss").asString());
        assertEquals(600, claims.path("exp").asLong() - claims.path("iat").asLong());
    }

    @Test
    void acceptsPkcs1KeysAsIssuedByGitHub() throws Exception {
        // Extract the PKCS#1 RSAPrivateKey from our PKCS#8 encoding (skip the fixed 26-byte header for 2048-bit keys).
        byte[] pkcs8 = keys.getPrivate().getEncoded();
        byte[] pkcs1 = java.util.Arrays.copyOfRange(pkcs8, 26, pkcs8.length);
        String pem = "-----BEGIN RSA PRIVATE KEY-----\\n" + Base64.getEncoder().encodeToString(pkcs1)
                + "\\n-----END RSA PRIVATE KEY-----";
        assertArrayEquals(pkcs8, GitHubAppClient.parseKey(pem).getEncoded());
        assertThrows(IllegalStateException.class, () -> GitHubAppClient.parseKey("-----BEGIN PRIVATE KEY-----AAAA-----END PRIVATE KEY-----"));
    }

    @Test
    void installationTokensAreScopedToOneRepositoryAndPermissions() throws Exception {
        AtomicReference<JsonNode> body = new AtomicReference<>();
        AtomicReference<String> auth = new AtomicReference<>();
        HttpServer server = HttpServer.create(new InetSocketAddress("127.0.0.1", 0), 0);
        server.createContext("/app/installations/1001/access_tokens", exchange -> {
            auth.set(exchange.getRequestHeaders().getFirst("Authorization"));
            body.set(JSON.readTree(exchange.getRequestBody().readAllBytes()));
            byte[] response = "{\"token\":\"ghs_scoped\",\"expires_at\":\"2026-12-08T01:00:00Z\"}".getBytes();
            exchange.sendResponseHeaders(201, response.length);
            exchange.getResponseBody().write(response);
            exchange.close();
        });
        server.createContext("/app/installations/9/access_tokens", exchange -> {
            exchange.sendResponseHeaders(404, -1);
            exchange.close();
        });
        server.start();
        try {
            var github = client("http://127.0.0.1:" + server.getAddress().getPort());
            assertEquals("ghs_scoped", github.installationToken(1001, 2001, Map.of("contents", "read")));
            assertTrue(auth.get().startsWith("Bearer ey"));
            assertEquals(List.of(2001L), JSON.convertValue(body.get().path("repository_ids"), List.class).stream()
                    .map(v -> ((Number) v).longValue()).toList());
            assertEquals("read", body.get().path("permissions").path("contents").asString());
            assertEquals(1, body.get().path("permissions").size());
            var error = assertThrows(GitHubAppClient.GitHubException.class,
                    () -> github.installationToken(9, 2001, Map.of("contents", "read")));
            assertEquals(404, error.status());
        } finally {
            server.stop(0);
        }
    }

    @Test
    void unconfiguredClientRefusesToSign() {
        var github = new GitHubAppClient("", "", "http://x", JSON, HttpClient.newHttpClient(), Clock.systemUTC());
        assertFalse(github.configured());
        assertThrows(IllegalStateException.class, github::jwt);
    }
}
