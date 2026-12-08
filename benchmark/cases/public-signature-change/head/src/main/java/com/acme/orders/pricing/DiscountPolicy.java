package com.acme.orders.pricing;

import java.math.BigDecimal;

public class DiscountPolicy {
    private final BigDecimal threshold;

    public DiscountPolicy(BigDecimal threshold) {
        this.threshold = threshold;
    }

    public BigDecimal apply(BigDecimal amount, String customer, boolean promo) {
        if (promo || amount.compareTo(threshold) >= 0 && isLoyal(customer)) {
            return amount.multiply(new BigDecimal("0.95"));
        }
        return amount;
    }

    private boolean isLoyal(String customer) {
        return customer.startsWith("vip-");
    }
}
