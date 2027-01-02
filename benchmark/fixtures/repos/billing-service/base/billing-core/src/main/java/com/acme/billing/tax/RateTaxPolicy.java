package com.acme.billing.tax;

import com.acme.billing.model.Money;
import com.acme.billing.port.TaxPolicy;

public abstract class RateTaxPolicy implements TaxPolicy {
    @Override
    public Money taxOn(Money net) {
        return net.percent(basisPoints());
    }

    protected abstract int basisPoints();
}
