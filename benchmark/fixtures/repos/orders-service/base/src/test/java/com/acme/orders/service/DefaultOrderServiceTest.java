package com.acme.orders.service;

import static org.junit.jupiter.api.Assertions.assertEquals;

import com.acme.orders.domain.Line;
import com.acme.orders.pricing.DiscountPolicy;
import com.acme.orders.pricing.PriceCalculator;
import com.acme.orders.repo.OrderRepository;
import java.math.BigDecimal;
import java.util.List;
import org.junit.jupiter.api.Test;

class DefaultOrderServiceTest {
    @Test
    void placesOrder() {
        var service = new DefaultOrderService(new OrderRepository(), new PriceCalculator(),
                new DiscountPolicy(new BigDecimal("1000")));
        var order = service.place("c-1", List.of(new Line("a", 1, BigDecimal.TEN)));
        assertEquals(1L, order.id());
    }
}
