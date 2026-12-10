package ai.codescope.github;

import java.io.ByteArrayOutputStream;
import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.nio.charset.StandardCharsets;
import java.security.GeneralSecurityException;
import java.security.KeyFactory;
import java.security.PrivateKey;
import java.security.Signature;
import java.security.spec.PKCS8EncodedKeySpec;
import java.time.Clock;
import java.time.Duration;
import java.util.Base64;
import java.util.List;
import java.util.Map;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Component;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.ObjectMapper;

/**
 * Minimal GitHub App client (JDK HttpClient, no SDK). Mints installation tokens narrowed to one
 * repository and explicit permissions; tokens are returned to callers and never stored or logged.
 */
@Component
public class GitHubAppClient {
    private static final Duration TIMEOUT = Duration.ofSeconds(10);
    private final String appId;
    private final PrivateKey key;
    private final String apiUrl;
    private final ObjectMapper json;
    private final HttpClient http;
    private final Clock clock;

    @Autowired
    public GitHubAppClient(@Value("${codescope.github.app-id:}") String appId,
                           @Value("${codescope.github.private-key:}") String privateKeyPem,
                           @Value("${codescope.github.api-url:https://api.github.com}") String apiUrl,
                           ObjectMapper json) {
        this(appId, privateKeyPem, apiUrl, json, HttpClient.newBuilder().connectTimeout(TIMEOUT)
                .followRedirects(HttpClient.Redirect.NEVER).build(), Clock.systemUTC());
    }

    GitHubAppClient(String appId, String privateKeyPem, String apiUrl, ObjectMapper json, HttpClient http, Clock clock) {
        this.appId = appId == null ? "" : appId.trim();
        this.key = this.appId.isEmpty() || privateKeyPem == null || privateKeyPem.isBlank() ? null : parseKey(privateKeyPem);
        this.apiUrl = apiUrl.endsWith("/") ? apiUrl.substring(0, apiUrl.length() - 1) : apiUrl;
        this.json = json;
        this.http = http;
        this.clock = clock;
    }

    public boolean configured() { return key != null; }

    public static class GitHubException extends RuntimeException {
        private final int status;
        public GitHubException(int status) { super("GitHub API returned " + status); this.status = status; }
        public int status() { return status; }
    }

    /** Installation token restricted to {@code repositoryId} and {@code permissions}. */
    public String installationToken(long installationId, long repositoryId, Map<String, String> permissions) {
        JsonNode body = send("POST", "/app/installations/" + installationId + "/access_tokens", "Bearer " + jwt(),
                Map.of("repository_ids", List.of(repositoryId), "permissions", permissions), 201);
        return body.path("token").asString();
    }

    public long createCheckRun(String fullName, String token, Map<String, Object> checkRun) {
        return send("POST", "/repos/" + fullName + "/check-runs", "Bearer " + token, checkRun, 201).path("id").asLong();
    }

    private JsonNode send(String method, String path, String authorization, Object payload, int expected) {
        HttpRequest request = HttpRequest.newBuilder(URI.create(apiUrl + path)).timeout(TIMEOUT)
                .header("Authorization", authorization)
                .header("Accept", "application/vnd.github+json")
                .header("X-GitHub-Api-Version", "2022-11-28")
                .header("User-Agent", "codescope-ai")
                .header("Content-Type", "application/json")
                .method(method, HttpRequest.BodyPublishers.ofString(json.writeValueAsString(payload)))
                .build();
        HttpResponse<String> response;
        try {
            response = http.send(request, HttpResponse.BodyHandlers.ofString());
        } catch (java.io.IOException e) {
            throw new GitHubException(503);
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
            throw new GitHubException(503);
        }
        if (response.statusCode() != expected) throw new GitHubException(response.statusCode());
        return json.readTree(response.body());
    }

    String jwt() {
        if (key == null) throw new IllegalStateException("GitHub App credentials are not configured");
        long now = clock.instant().getEpochSecond();
        String header = b64(json.writeValueAsBytes(Map.of("alg", "RS256", "typ", "JWT")));
        // iat is backdated 60s for clock skew; GitHub allows at most 10 minutes of validity.
        String claims = b64(json.writeValueAsBytes(Map.of("iat", now - 60, "exp", now + 540, "iss", appId)));
        try {
            Signature signer = Signature.getInstance("SHA256withRSA");
            signer.initSign(key);
            signer.update((header + "." + claims).getBytes(StandardCharsets.US_ASCII));
            return header + "." + claims + "." + b64(signer.sign());
        } catch (GeneralSecurityException e) {
            throw new IllegalStateException("Unable to sign GitHub App JWT", e);
        }
    }

    private static String b64(byte[] bytes) { return Base64.getUrlEncoder().withoutPadding().encodeToString(bytes); }

    /** Accepts PKCS#8 ("PRIVATE KEY") and the PKCS#1 ("RSA PRIVATE KEY") format GitHub issues. */
    static PrivateKey parseKey(String pem) {
        String normalized = pem.replace("\\n", "\n");
        boolean pkcs1 = normalized.contains("BEGIN RSA PRIVATE KEY");
        String base64 = normalized.replaceAll("-----[A-Z ]+-----", "").replaceAll("\\s", "");
        byte[] der = Base64.getDecoder().decode(base64);
        try {
            return KeyFactory.getInstance("RSA").generatePrivate(new PKCS8EncodedKeySpec(pkcs1 ? wrapPkcs1(der) : der));
        } catch (GeneralSecurityException e) {
            throw new IllegalStateException("Invalid GitHub App private key");
        }
    }

    private static byte[] wrapPkcs1(byte[] pkcs1) {
        byte[] algorithm = {0x30, 0x0d, 0x06, 0x09, 0x2a, (byte) 0x86, 0x48, (byte) 0x86, (byte) 0xf7, 0x0d, 0x01, 0x01, 0x01, 0x05, 0x00};
        byte[] version = {0x02, 0x01, 0x00};
        byte[] octets = der(0x04, pkcs1);
        ByteArrayOutputStream body = new ByteArrayOutputStream();
        body.writeBytes(version);
        body.writeBytes(algorithm);
        body.writeBytes(octets);
        return der(0x30, body.toByteArray());
    }

    private static byte[] der(int tag, byte[] content) {
        ByteArrayOutputStream out = new ByteArrayOutputStream();
        out.write(tag);
        int length = content.length;
        if (length < 0x80) {
            out.write(length);
        } else {
            int bytes = (32 - Integer.numberOfLeadingZeros(length) + 7) / 8;
            out.write(0x80 | bytes);
            for (int i = bytes - 1; i >= 0; i--) out.write((length >> (8 * i)) & 0xff);
        }
        out.writeBytes(content);
        return out.toByteArray();
    }
}
