package com.acme.billing.tax;

import org.springframework.core.annotation.Order;
import org.springframework.stereotype.Component;

@Component
@Order(1)
public class ReducedTaxPolicy extends RateTaxPolicy {
    private static final String REGION = "ISLANDS";

    @Override
    public boolean appliesTo(String region) {
        return REGION.equalsIgnoreCase(region);
    }

    @Override
    protected int basisPoints() {
        return 700;
    }
}
