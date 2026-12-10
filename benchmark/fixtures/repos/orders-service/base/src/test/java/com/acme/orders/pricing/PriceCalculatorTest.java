package com.acme.orders.pricing;

import static org.junit.jupiter.api.Assertions.assertEquals;

import com.acme.orders.domain.Line;
import java.math.BigDecimal;
import java.util.List;
import org.junit.jupiter.api.Test;

class PriceCalculatorTest {
    @Test
    void sumsLines() {
        var lines = List.of(new Line("a", 2, new BigDecimal("1.50")));
        assertEquals(new BigDecimal("3.00"), new PriceCalculator().total(lines));
    }
}
