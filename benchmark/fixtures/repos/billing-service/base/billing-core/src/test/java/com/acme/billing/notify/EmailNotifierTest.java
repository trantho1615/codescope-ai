package com.acme.billing.notify;

import static org.junit.jupiter.api.Assertions.assertEquals;

import java.util.List;
import org.junit.jupiter.api.Test;

class EmailNotifierTest {
    @Test
    void signsMessages() {
        EmailNotifier notifier = new EmailNotifier();
        notifier.send("ann", "hello");
        assertEquals(List.of("ann: hello - Billing"), notifier.sent());
    }
}
