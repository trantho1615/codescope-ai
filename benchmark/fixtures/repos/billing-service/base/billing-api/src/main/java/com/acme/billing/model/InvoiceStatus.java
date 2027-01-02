package com.acme.billing.model;

public enum InvoiceStatus {
    OPEN,
    PAID;

    public boolean isSettled() {
        return this == PAID;
    }
}
