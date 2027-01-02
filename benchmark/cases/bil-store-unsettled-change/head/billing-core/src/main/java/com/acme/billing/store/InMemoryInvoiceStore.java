package com.acme.billing.store;

import com.acme.billing.model.Invoice;
import com.acme.billing.port.InvoiceStore;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import org.springframework.stereotype.Repository;

@Repository
public class InMemoryInvoiceStore implements InvoiceStore {
    private final Map<String, Invoice> invoices = new LinkedHashMap<>();

    @Override
    public Optional<Invoice> byKey(String key) {
        return Optional.ofNullable(invoices.get(key));
    }

    @Override
    public void put(Invoice value) {
        invoices.put(value.id(), value);
    }

    @Override
    public List<Invoice> unsettled() {
        return invoices.values().stream().filter(i -> !i.status().isSettled()).limit(100).toList();
    }
}
