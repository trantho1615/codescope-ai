package com.acme.billing.payment;

import com.acme.billing.model.Money;
import com.acme.billing.port.PaymentGateway;

public class RetryingGateway implements PaymentGateway {
    private static final int ATTEMPTS = 2;

    private final PaymentGateway delegate;

    public RetryingGateway(PaymentGateway delegate) {
        this.delegate = delegate;
    }

    @Override
    public String charge(String customer, Money amount) {
        IllegalStateException last = null;
        for (int attempt = 0; attempt < ATTEMPTS; attempt++) {
            try {
                return delegate.charge(customer, amount);
            } catch (IllegalStateException e) {
                if (last != null) {
                    e.addSuppressed(last);
                }
                last = e;
            }
        }
        throw last;
    }
}
