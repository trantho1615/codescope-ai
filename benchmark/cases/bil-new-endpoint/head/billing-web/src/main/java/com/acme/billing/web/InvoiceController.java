package com.acme.billing.web;

import com.acme.billing.port.BillingService;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequestMapping("/invoices")
public class InvoiceController {
    private final BillingService billing;

    public InvoiceController(BillingService billing) {
        this.billing = billing;
    }

    @GetMapping("/{id}")
    public InvoiceView show(@PathVariable String id) {
        return InvoiceView.from(billing.find(id));
    }

    @GetMapping("/{id}/status")
    public String status(@PathVariable String id) {
        return billing.find(id).status().name();
    }

    @GetMapping("/{id}/total")
    public long total(@PathVariable String id) {
        return billing.total(id).cents();
    }

    @PostMapping("/{id}/payments")
    public String pay(@PathVariable String id) {
        return billing.pay(id);
    }
}
