package com.acme.orders.domain;

import java.math.BigDecimal;

public record Line(String sku, int quantity, BigDecimal unitPrice) {
    public BigDecimal amount() {
        return unitPrice.multiply(BigDecimal.valueOf(quantity));
    }
}
