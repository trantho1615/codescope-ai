package com.acme.billing.service;

import com.acme.billing.model.Invoice;
import com.acme.billing.model.Money;
import com.acme.billing.notify.MessageTemplates;
import com.acme.billing.port.BillingService;
import com.acme.billing.port.InvoiceStore;
import com.acme.billing.port.Notifier;
import com.acme.billing.port.PaymentGateway;
import com.acme.billing.tax.TaxPolicies;
import org.springframework.stereotype.Service;

@Service
public class DefaultBillingService implements BillingService {
    private final InvoiceStore store;
    private final TaxPolicies taxes;
    private final PaymentGateway gateway;
    private final Notifier notifier;

    public DefaultBillingService(InvoiceStore store, TaxPolicies taxes, PaymentGateway gateway, Notifier notifier) {
        this.store = store;
        this.taxes = taxes;
        this.gateway = gateway;
        this.notifier = notifier;
    }

    @Override
    public Invoice find(String invoiceId) {
        return store.require(invoiceId);
    }

    @Override
    public Money total(String invoiceId) {
        return totalOf(find(invoiceId));
    }

    @Override
    public String pay(String invoiceId) {
        Invoice invoice = find(invoiceId);
        String reference = gateway.charge(invoice.customer(), totalOf(invoice));
        invoice.markPaid();
        store.put(invoice);
        notifier.send(invoice.customer(), MessageTemplates.receipt(invoice, reference));
        return reference;
    }

    @Override
    public boolean settled(String invoiceId) {
        return find(invoiceId).status().isSettled();
    }

    private Money totalOf(Invoice invoice) {
        return invoice.subtotal().plus(taxes.taxFor(invoice));
    }
}
