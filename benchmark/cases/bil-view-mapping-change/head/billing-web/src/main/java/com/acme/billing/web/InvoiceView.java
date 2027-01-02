package com.acme.billing.web;

import com.acme.billing.model.Invoice;

public record InvoiceView(String id, String customer, String status) {
    public static InvoiceView from(Invoice invoice) {
        return new InvoiceView(invoice.id(), invoice.customer(), invoice.status().name().toLowerCase());
    }
}
