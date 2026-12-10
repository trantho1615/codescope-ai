package com.acme.orders.service;

import com.acme.orders.domain.Line;
import com.acme.orders.domain.Order;
import com.acme.orders.pricing.DiscountPolicy;
import com.acme.orders.pricing.PriceCalculator;
import com.acme.orders.repo.OrderRepository;
import java.math.BigDecimal;
import java.util.List;
import java.util.Optional;

public class DefaultOrderService implements OrderService {
    private final OrderRepository repository;
    private final PriceCalculator calculator;
    private final DiscountPolicy discounts;

    public DefaultOrderService(OrderRepository repository, PriceCalculator calculator, DiscountPolicy discounts) {
        this.repository = repository;
        this.calculator = calculator;
        this.discounts = discounts;
    }

    @Override
    public Optional<Order> find(long id) {
        return repository.findById(id);
    }

    @Override
    public Order place(String customer, List<Line> lines) {
        validate(lines);
        BigDecimal total = discounts.apply(calculator.total(lines), customer);
        return repository.save(new Order(repository.nextId(), customer, List.copyOf(lines), total));
    }

    @Override
    public void cancel(long id) {
        repository.findById(id);
    }

    private void validate(List<Line> lines) {
        if (lines.isEmpty()) {
            throw new IllegalArgumentException("empty order");
        }
    }
}
