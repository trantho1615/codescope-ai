package com.acme.billing.tax;

import org.springframework.core.annotation.Order;
import org.springframework.stereotype.Component;

@Component
@Order(0)
public class ExportTaxPolicy extends RateTaxPolicy {
    @Override
    public boolean appliesTo(String region) {
        return "EXPORT".equals(region);
    }

    @Override
    protected int basisPoints() {
        return 0;
    }
}
