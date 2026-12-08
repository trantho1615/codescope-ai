package com.acme.orders.pricing;

import static org.junit.jupiter.api.Assertions.assertEquals;

import com.acme.orders.domain.Line;
import java.math.BigDecimal;
import java.util.List;
import org.junit.jupiter.api.Test;

class PriceCalculatorTest {
    @Test
    void sumsLines() {
        var lines = List.of(new Line("a", 4, new BigDecimal("0.75")));
        assertEquals(new BigDecimal("3.00"), new PriceCalculator().total(lines));
    }
}
