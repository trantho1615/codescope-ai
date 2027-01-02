package com.acme.billing.payment;

import static org.junit.jupiter.api.Assertions.assertEquals;

import com.acme.billing.model.Money;
import org.junit.jupiter.api.Test;

class RetryingGatewayTest {
    private int calls;

    @Test
    void retriesOnce() {
        RetryingGateway gateway = new RetryingGateway((customer, amount, currency) -> {
            if (calls++ == 0) {
                throw new IllegalStateException("declined");
            }
            return "ok";
        });
        assertEquals("ok", gateway.charge("ann", Money.of(5), "EUR"));
    }
}
