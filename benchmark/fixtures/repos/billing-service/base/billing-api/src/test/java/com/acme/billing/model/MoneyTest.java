package com.acme.billing.model;

import static org.junit.jupiter.api.Assertions.assertEquals;

import org.junit.jupiter.api.Test;

class MoneyTest {
    @Test
    void addsAmounts() {
        assertEquals(Money.of(300), Money.of(100).plus(Money.of(200)));
    }

    @Test
    void appliesRate() {
        assertEquals(Money.of(200), Money.of(1_000).percent(2_000));
    }
}
