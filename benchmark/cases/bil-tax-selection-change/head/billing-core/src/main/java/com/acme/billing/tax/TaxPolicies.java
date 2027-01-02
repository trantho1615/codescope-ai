package com.acme.billing.tax;

import com.acme.billing.model.Invoice;
import com.acme.billing.model.Money;
import com.acme.billing.port.TaxPolicy;
import java.util.List;
import org.springframework.stereotype.Component;

@Component
public class TaxPolicies {
    private final List<TaxPolicy> policies;

    public TaxPolicies(List<TaxPolicy> policies) {
        this.policies = policies;
    }

    public Money taxFor(Invoice invoice) {
        for (TaxPolicy policy : policies) {
            if (policy.appliesTo(invoice.region())) {
                Money net = invoice.subtotal();
                return policy.taxOn(net);
            }
        }
        return Money.ZERO;
    }
}
