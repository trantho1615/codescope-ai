package com.acme.billing.port;

import com.acme.billing.model.Invoice;
import java.util.List;

public interface InvoiceStore extends Store<Invoice, String> {
    List<Invoice> unsettled();
}
