package com.acme.billing.tax;

import static org.junit.jupiter.api.Assertions.assertEquals;

import com.acme.billing.model.Invoice;
import com.acme.billing.model.InvoiceLine;
import com.acme.billing.model.Money;
import java.time.LocalDate;
import java.util.List;
import org.junit.jupiter.api.Test;

class TaxPoliciesTest {
    @Test
    void picksPolicyByRegion() {
        TaxPolicies policies = new TaxPolicies(List.of(new ReducedTaxPolicy(), new StandardTaxPolicy()));
        Invoice invoice = new Invoice("i1", "ann", "ISLANDS", LocalDate.EPOCH,
                List.of(new InvoiceLine("seat", 1, Money.of(1_000))));
        assertEquals(Money.of(70), policies.taxFor(invoice));
    }
}
