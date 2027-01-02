package com.acme.billing.service;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertThrows;

import com.acme.billing.error.NotFoundException;
import com.acme.billing.model.Invoice;
import com.acme.billing.model.InvoiceLine;
import com.acme.billing.model.Money;
import com.acme.billing.notify.EmailNotifier;
import com.acme.billing.payment.CardGateway;
import com.acme.billing.store.InMemoryInvoiceStore;
import com.acme.billing.tax.StandardTaxPolicy;
import com.acme.billing.tax.TaxPolicies;
import java.time.LocalDate;
import java.util.List;
import org.junit.jupiter.api.Test;

class DefaultBillingServiceTest {
    private final InMemoryInvoiceStore store = new InMemoryInvoiceStore();
    private final DefaultBillingService service = new DefaultBillingService(store,
            new TaxPolicies(List.of(new StandardTaxPolicy())), new CardGateway(), new EmailNotifier());

    @Test
    void chargesTotalWithTax() {
        store.put(new Invoice("i1", "ann", "MAIN", LocalDate.EPOCH,
                List.of(new InvoiceLine("seat", 2, Money.of(500)))));
        assertEquals("card-ann-1200", service.pay("i1"));
    }

    @Test
    void unknownInvoiceIsReported() {
        assertThrows(NotFoundException.class, () -> service.find("nope"));
    }
}
