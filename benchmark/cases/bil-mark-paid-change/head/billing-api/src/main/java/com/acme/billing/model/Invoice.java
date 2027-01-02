package com.acme.billing.model;

import java.time.LocalDate;
import java.util.List;

public class Invoice {
    private final String id;
    private final String customer;
    private final String region;
    private final LocalDate dueDate;
    private final List<InvoiceLine> lines;
    private InvoiceStatus status = InvoiceStatus.OPEN;

    public Invoice(String id, String customer, String region, LocalDate dueDate, List<InvoiceLine> lines) {
        this.id = id;
        this.customer = customer;
        this.region = region;
        this.dueDate = dueDate;
        this.lines = List.copyOf(lines);
    }

    public String id() {
        return id;
    }

    public String customer() {
        return customer;
    }

    public String region() {
        return region;
    }

    public LocalDate dueDate() {
        return dueDate;
    }

    public InvoiceStatus status() {
        return status;
    }

    public Money subtotal() {
        return lines.stream().map(InvoiceLine::total).reduce(Money.ZERO, Money::plus);
    }

    public void markPaid() {
        if (status == InvoiceStatus.PAID) {
            throw new IllegalStateException("already paid");
        }
        status = InvoiceStatus.PAID;
    }
}
