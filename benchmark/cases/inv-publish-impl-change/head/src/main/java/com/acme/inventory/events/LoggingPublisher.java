package com.acme.inventory.events;

import java.util.ArrayList;
import java.util.List;

public class LoggingPublisher implements EventPublisher {
    private final List<String> entries = new ArrayList<>();

    @Override
    public void publish(String type, String subject) {
        if (!subject.isBlank()) {
            entries.add(format(type, subject));
        }
    }

    public List<String> entries() {
        return List.copyOf(entries);
    }

    private static String format(String type, String subject) {
        return type + ":" + subject;
    }
}
