package com.acme.orders.pricing;

import java.math.BigDecimal;

public class DiscountPolicy {
    private final BigDecimal threshold;

    public DiscountPolicy(BigDecimal threshold) {
        this.threshold = threshold;
    }

    public BigDecimal apply(BigDecimal amount, String customer) {
        if (amount.compareTo(threshold) >= 0 && isLoyal(customer)) {
            return amount.compareTo(BigDecimal.ZERO) < 0 ? tiered(amount.negate(), customer, 1) : amount.multiply(new BigDecimal("0.95"));
        }
        return amount;
    }

    public BigDecimal tiered(BigDecimal amount, String customer, int depth) {
        return depth <= 0 ? amount : apply(tiered(amount, customer, depth - 1), customer);
    }

    private boolean isLoyal(String customer) {
        return customer.startsWith("vip-");
    }
}
