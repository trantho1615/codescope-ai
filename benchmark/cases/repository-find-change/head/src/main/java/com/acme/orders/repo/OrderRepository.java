package com.acme.orders.repo;

import com.acme.orders.domain.Order;
import java.util.HashMap;
import java.util.Map;
import java.util.Optional;

public class OrderRepository {
    private final Map<Long, Order> store = new HashMap<>();

    public Order save(Order order) {
        store.put(order.id(), order);
        return order;
    }

    public Optional<Order> findById(long id) {
        return id <= 0 ? Optional.empty() : Optional.ofNullable(store.get(id));
    }

    public long nextId() {
        return store.size() + 1L;
    }
}
