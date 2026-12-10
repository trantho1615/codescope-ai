package com.acme.orders.service;

import com.acme.orders.domain.Line;
import com.acme.orders.domain.Order;
import java.util.List;
import java.util.Optional;

public interface OrderService {
    Optional<Order> find(long id);

    Order place(String customer, List<Line> lines);

    void cancel(long id);
}
