package com.acme.inventory.util;

import static org.junit.jupiter.api.Assertions.assertThrows;

import org.junit.jupiter.api.Test;

class QuantitiesTest {
    @Test
    void rejectsNegative() {
        assertThrows(IllegalArgumentException.class, () -> Quantities.requireNonNegative(-1));
    }
}
