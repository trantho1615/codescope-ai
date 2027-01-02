package com.acme.billing.port;

import com.acme.billing.model.Money;

public interface TaxPolicy {
    boolean appliesTo(String region);

    Money taxOn(Money net);
}
