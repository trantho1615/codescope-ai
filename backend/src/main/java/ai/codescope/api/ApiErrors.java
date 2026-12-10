package ai.codescope.api;

import jakarta.servlet.http.HttpServletRequest;
import java.util.Map;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.ExceptionHandler;
import org.springframework.web.bind.annotation.RestControllerAdvice;
import org.springframework.web.method.annotation.MethodArgumentTypeMismatchException;
import org.springframework.http.converter.HttpMessageNotReadableException;

@RestControllerAdvice
public class ApiErrors {
    private static final Logger LOG = LoggerFactory.getLogger(ApiErrors.class);
    @ExceptionHandler(ApiException.class)
    ResponseEntity<?> known(ApiException e, HttpServletRequest r) {
        return error(e.status(), e.code(), e.getMessage(), r);
    }
    @ExceptionHandler({MethodArgumentTypeMismatchException.class, HttpMessageNotReadableException.class})
    ResponseEntity<?> malformed(Exception e, HttpServletRequest r) {
        return error(400, "INVALID_REQUEST", "Malformed request", r);
    }
    @ExceptionHandler(org.springframework.web.servlet.resource.NoResourceFoundException.class)
    ResponseEntity<?> missingRoute(Exception e, HttpServletRequest r) {
        return error(404, "NOT_FOUND", "Resource not found", r);
    }
    @ExceptionHandler(org.springframework.web.HttpRequestMethodNotSupportedException.class)
    ResponseEntity<?> unsupportedMethod(Exception e, HttpServletRequest r) {
        return error(405, "METHOD_NOT_ALLOWED", "HTTP method not supported", r);
    }
    @ExceptionHandler(Exception.class)
    ResponseEntity<?> unexpected(Exception e, HttpServletRequest r) {
        LOG.error("request_failed correlationId={} errorType={}", r.getAttribute("correlationId"), e.getClass().getSimpleName());
        return error(500, "INTERNAL_ERROR", "Request could not be completed", r);
    }
    private ResponseEntity<?> error(int status, String code, String message, HttpServletRequest request) {
        return ResponseEntity.status(status).body(Map.of("code", code, "message", message,
                "correlationId", request.getAttribute("correlationId")));
    }
}
