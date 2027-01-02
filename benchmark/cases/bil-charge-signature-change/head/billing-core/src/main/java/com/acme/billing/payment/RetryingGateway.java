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
    public String charge(String customer, Money amount, String currency) {
        IllegalStateException last = null;
        for (int attempt = 0; attempt < ATTEMPTS; attempt++) {
            try {
                return delegate.charge(customer, amount, currency);
            } catch (IllegalStateException e) {
                last = e;
            }
        }
        throw last;
    }
}
