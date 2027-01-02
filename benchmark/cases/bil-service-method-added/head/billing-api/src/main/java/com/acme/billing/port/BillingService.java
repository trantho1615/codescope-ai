package com.acme.billing.port;

import com.acme.billing.model.Invoice;
import com.acme.billing.model.Money;

public interface BillingService {
    Invoice find(String invoiceId);

    boolean settled(String invoiceId);

    Money total(String invoiceId);

    String pay(String invoiceId);
}
