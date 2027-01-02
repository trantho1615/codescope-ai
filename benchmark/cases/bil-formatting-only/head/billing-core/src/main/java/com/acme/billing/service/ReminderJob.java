package com.acme.billing.service;

import com.acme.billing.model.Invoice;
import com.acme.billing.notify.MessageTemplates;
import com.acme.billing.port.InvoiceStore;
import com.acme.billing.port.Notifier;
import java.time.LocalDate;
import org.springframework.stereotype.Component;

@Component
public class ReminderJob {
    private static final int GRACE_DAYS = 3;

    private final InvoiceStore store;
    private final Notifier notifier;

    public ReminderJob(InvoiceStore store, Notifier notifier) {
        this.store = store;
        this.notifier = notifier;
    }

    public int run(LocalDate today) {
        // Counts the reminders sent in this run.
        int reminders = 0;

        for (Invoice invoice : store.unsettled()) {
            if (isLate(invoice, today)) {
                notifier.send(invoice.customer(), MessageTemplates.reminder(invoice));
                reminders++;
            }
        }
        return reminders;
    }

    private boolean isLate(Invoice invoice, LocalDate today) {
        return invoice.dueDate().plusDays(GRACE_DAYS).isBefore(today);
    }
}
