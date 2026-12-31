package com.acme.inventory.events;

public interface EventPublisher {
    void publish(String type, String subject);
}
