package com.acme.billing.error;

public class NotFoundException extends RuntimeException {
    public NotFoundException(String key) {
        super("No such record: " + key);
    }
}
