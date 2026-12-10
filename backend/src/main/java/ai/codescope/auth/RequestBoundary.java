package ai.codescope.auth;

import jakarta.servlet.FilterChain;
import jakarta.servlet.ServletException;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.util.Map;
import java.util.Set;
import java.util.UUID;
import org.slf4j.MDC;
import org.springframework.stereotype.Component;
import org.springframework.web.filter.OncePerRequestFilter;
import tools.jackson.databind.ObjectMapper;

/**
 * Correlation IDs plus credential separation: /internal/** needs the worker token, everything else
 * the API token. Only the signed webhook, status-only probes and the metrics scrape are anonymous.
 */
@Component
public class RequestBoundary extends OncePerRequestFilter {
    private static final Set<String> ANONYMOUS_GET = Set.of(
            "/actuator/health", "/actuator/health/liveness", "/actuator/health/readiness", "/actuator/prometheus");
    private final LocalAccess access;
    private final ObjectMapper json;

    public RequestBoundary(LocalAccess access, ObjectMapper json) { this.access = access; this.json = json; }

    @Override
    protected void doFilterInternal(HttpServletRequest request, HttpServletResponse response, FilterChain chain)
            throws ServletException, IOException {
        String correlation = UUID.randomUUID().toString();
        String incoming = request.getHeader("X-Correlation-ID");
        if (incoming != null && incoming.matches("[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")) {
            correlation = incoming;
        }
        request.setAttribute("correlationId", correlation);
        response.setHeader("X-Correlation-ID", correlation);
        response.setHeader("X-Content-Type-Options", "nosniff");
        response.setHeader("Cache-Control", "no-store");
        MDC.put("correlationId", correlation);
        try {
            String path = request.getServletPath();
            boolean anonymous = (path.equals("/webhooks/github") && request.getMethod().equals("POST"))
                    || (ANONYMOUS_GET.contains(path) && request.getMethod().equals("GET"));
            String token = path.startsWith("/internal/") ? access.workerToken() : access.apiToken();
            if (!anonymous && !matches(request.getHeader("Authorization"), token)) {
                response.setStatus(401);
                response.setContentType("application/json");
                response.getWriter().write(json.writeValueAsString(Map.of("code", "UNAUTHORIZED",
                        "message", "Valid credentials required", "correlationId", correlation)));
                return;
            }
            chain.doFilter(request, response);
        } finally {
            MDC.remove("correlationId");
        }
    }

    private boolean matches(String header, String token) {
        return header != null && MessageDigest.isEqual(header.getBytes(StandardCharsets.UTF_8),
                ("Bearer " + token).getBytes(StandardCharsets.UTF_8));
    }
}
