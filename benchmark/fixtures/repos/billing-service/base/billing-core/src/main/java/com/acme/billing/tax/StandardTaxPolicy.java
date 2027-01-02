package com.acme.billing.tax;

import org.springframework.core.annotation.Order;
import org.springframework.stereotype.Component;

@Component
@Order(2)
public class StandardTaxPolicy extends RateTaxPolicy {
    @Override
    public boolean appliesTo(String region) {
        return true;
    }

    @Override
    protected int basisPoints() {
        return 2_000;
    }
}
