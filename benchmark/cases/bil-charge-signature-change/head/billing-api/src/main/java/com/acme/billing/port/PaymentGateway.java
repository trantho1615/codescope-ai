package com.acme.billing.port;

import com.acme.billing.model.Money;

public interface PaymentGateway {
    String charge(String customer, Money amount, String currency);
}
