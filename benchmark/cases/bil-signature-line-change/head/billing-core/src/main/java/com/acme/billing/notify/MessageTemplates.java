package com.acme.billing.notify;

import com.acme.billing.model.Invoice;

public final class MessageTemplates {
    private MessageTemplates() {
    }

    public static String reminder(Invoice invoice) {
        return "Invoice " + invoice.id() + " was due on " + invoice.dueDate();
    }

    public static String receipt(Invoice invoice, String reference) {
        return "Invoice " + invoice.id() + " paid: " + reference;
    }

    static String sign(String message) {
        return message + " -- Billing team";
    }
}
