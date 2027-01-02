package com.acme.billing.model;

public record InvoiceLine(String description, int quantity, Money unitPrice) {
    public Money total() {
        return unitPrice.times(Math.max(0, quantity));
    }
}
