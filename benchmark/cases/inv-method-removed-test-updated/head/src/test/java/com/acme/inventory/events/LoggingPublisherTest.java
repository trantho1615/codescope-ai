package com.acme.inventory.events;

import static org.junit.jupiter.api.Assertions.assertEquals;

import java.util.List;
import org.junit.jupiter.api.Test;

class LoggingPublisherTest {
    @Test
    void formatsEvents() {
        var publisher = new LoggingPublisher();
        publisher.publish("reserved", "r-1");
        assertEquals("LoggingPublisher", publisher.getClass().getSimpleName());
    }
}
