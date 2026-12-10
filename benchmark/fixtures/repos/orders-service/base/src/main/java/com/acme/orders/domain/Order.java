package com.acme.orders.domain;

import java.math.BigDecimal;
import java.util.List;

public record Order(long id, String customer, List<Line> lines, BigDecimal total) {
}
