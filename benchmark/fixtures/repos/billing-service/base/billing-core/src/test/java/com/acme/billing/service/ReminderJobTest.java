package com.acme.billing.service;

import static org.junit.jupiter.api.Assertions.assertEquals;

import com.acme.billing.model.Invoice;
import com.acme.billing.notify.EmailNotifier;
import com.acme.billing.store.InMemoryInvoiceStore;
import java.time.LocalDate;
import java.util.List;
import org.junit.jupiter.api.Test;

class ReminderJobTest {
    @Test
    void remindsAfterGracePeriod() {
        InMemoryInvoiceStore store = new InMemoryInvoiceStore();
        store.put(new Invoice("i1", "ann", "MAIN", LocalDate.of(2026, 1, 1), List.of()));
        assertEquals(1, new ReminderJob(store, new EmailNotifier()).run(LocalDate.of(2026, 1, 10)));
    }
}
