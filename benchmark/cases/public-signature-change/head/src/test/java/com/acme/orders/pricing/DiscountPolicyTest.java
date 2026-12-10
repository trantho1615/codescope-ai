package com.acme.orders.pricing;

import static org.junit.jupiter.api.Assertions.assertEquals;

import java.math.BigDecimal;
import org.junit.jupiter.api.Test;

class DiscountPolicyTest {
    @Test
    void discountsLoyalCustomers() {
        var policy = new DiscountPolicy(new BigDecimal("100"));
        assertEquals(new BigDecimal("190.00"), policy.apply(new BigDecimal("200"), "vip-1", false));
    }
}
