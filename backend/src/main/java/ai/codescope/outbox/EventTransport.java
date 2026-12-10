package ai.codescope.outbox;

import java.util.UUID;

public interface EventTransport {
    void publish(UUID eventId, String eventType, String payload) throws Exception;
}
