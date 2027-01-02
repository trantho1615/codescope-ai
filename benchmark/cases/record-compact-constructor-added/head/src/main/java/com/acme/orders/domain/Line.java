package com.acme.orders.domain;

import java.math.BigDecimal;

public record Line(String sku, int quantity, BigDecimal unitPrice) {
    public Line {
        if (quantity < 1) {
            throw new IllegalArgumentException("quantity");
        }
    }

    public BigDecimal amount() {
        return unitPrice.multiply(BigDecimal.valueOf(quantity));
    }
}
