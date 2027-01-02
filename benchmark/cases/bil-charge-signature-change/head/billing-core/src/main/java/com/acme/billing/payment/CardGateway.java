package com.acme.billing.payment;

import com.acme.billing.model.Money;
import com.acme.billing.port.PaymentGateway;

public class CardGateway implements PaymentGateway {
    @Override
    public String charge(String customer, Money amount, String currency) {
        return reference(customer, amount);
    }

    private static String reference(String customer, Money amount) {
        return "card-" + customer + "-" + amount.cents();
    }
}
