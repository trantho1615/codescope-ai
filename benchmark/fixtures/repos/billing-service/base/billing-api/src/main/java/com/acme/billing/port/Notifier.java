package com.acme.billing.port;

public interface Notifier {
    void send(String recipient, String message);
}
